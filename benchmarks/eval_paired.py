"""Paired native vs native+ASEP live evaluation (ARCH §11, directive Phase 5).

Live runs happen ONLY with explicit authorization: set ASEP_LIVE_EVAL=1 and
ASEP_EVAL_MODEL=<provider/model>. Without that guard the runner refuses to
call any model. `--dry-run` builds every fixture, validates oracles against
golden synthetic artifacts, and exercises aggregation without model calls.
Dry-run output is synthetic plumbing only: it can never qualify AC-14.

Metric: T_v = total attributable tokens (all scheduled runs incl. failures)
divided by accepted completed tasks (core.evaluation). Every qualification
predicate in the report is derived from recorded evidence (B07): missing
evidence yields UNKNOWN/EXPERIMENTAL, never PASS. AC-14 stays EXPERIMENTAL
while any blocker applies (synthetic data, pilot scale, incomplete usage,
unmatched pairs, missing hard-constraint evidence, correctness regression,
or no demonstrated token reduction).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from asep.core.evaluation import (  # noqa: E402
    UsageEvent,
    aggregate_attempts,
    evaluate_eligibility,
    saving,
    tokens_per_accepted,
)

TIMEOUT_S = int(os.environ.get("ASEP_EVAL_TIMEOUT", "280"))
DEFAULT_SEED = int(os.environ.get("ASEP_EVAL_SEED", "20261208"))


# ---------------------------------------------------------------------------
# Provider token semantics (B07.2)
# ---------------------------------------------------------------------------
# OpenCode step_finish events normalize provider usage through the Vercel
# AI SDK: `input`/`output` are totals; `cache.read` is a subset of input,
# `reasoning` is a subset of output, and `cache.write` (cache creation) is
# likewise part of the input total. Summing breakdowns again would double
# count, so the parser records subset semantics explicitly. Fields that are
# present but malformed make the event unavailable (missing), never zero;
# merely absent breakdown fields default to 0 without affecting totals.

OPENCODE_TOKEN_SEMANTICS = {
    "input_total_includes_cache": True,
    "output_total_includes_reasoning": True,
    "cache_write_subset_of_input": True,
}


@dataclass(frozen=True)
class TokenSemanticsEvidence:
    """What was actually checked against one harness version (D04)."""

    harness_version: str
    checked_events: int = 0
    cache_read_events: int = 0
    reasoning_events: int = 0
    violations: tuple[str, ...] = ()

    @property
    def version_known(self) -> bool:
        return bool(self.harness_version) and self.harness_version != "opencode unavailable"

    @property
    def verified(self) -> bool:
        # A version string alone is not evidence: the subset relationships
        # must have been exercised and hold on real events.
        return (
            self.version_known
            and not self.violations
            and (self.cache_read_events + self.reasoning_events) > 0
        )


def validate_token_semantics(
    events: list[UsageEvent], harness_version: str
) -> TokenSemanticsEvidence:
    """Check claimed subset semantics against the observed provider events.

    `cache.write` is part of the input total by claim but is not carried in
    UsageEvent, so only the cache-read and reasoning subset relationships can
    be validated from evidence. Unvalidated is unverified, never assumed.
    """
    checked = cache_read = reasoning = 0
    violations: list[str] = []
    for event in events:
        if event.provenance != "measured":
            continue
        checked += 1
        if event.cached_subset_of_input and event.cached_input_tokens > event.input_tokens:
            violations.append(
                f"cached_input {event.cached_input_tokens} > input {event.input_tokens}"
            )
        if event.reasoning_subset_of_output and event.reasoning_tokens > event.output_tokens:
            violations.append(f"reasoning {event.reasoning_tokens} > output {event.output_tokens}")
        if event.cached_input_tokens:
            cache_read += 1
        if event.reasoning_tokens:
            reasoning += 1
    return TokenSemanticsEvidence(
        harness_version=harness_version,
        checked_events=checked,
        cache_read_events=cache_read,
        reasoning_events=reasoning,
        violations=tuple(violations),
    )


def _nonneg_int(value: Any) -> int | None:
    """Strict token field: only a non-negative JSON integer is measured.

    Strings, floats and booleans are malformed and become unavailable
    (missing), never silently coerced (C06).
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


# ---------------------------------------------------------------------------
# Tasks: representative workloads with independent oracles (B07.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    task_id: str
    family: str
    prompt: str
    build: Callable[[Path], None]
    oracle: Callable[[Path, str, Path | None], bool]
    golden: Callable[[Path], str]
    # Declared per task: representation is a claim with a workload behind it,
    # never an unsupported default (C06).
    representative: bool
    # Mechanisms this workload is meant to exercise (D05). One mechanism's
    # effectiveness is never generalized to the whole architecture.
    optimization_targets: tuple[str, ...] = ()
    # A workload whose output is legitimately below the admission threshold:
    # a correct bypass there is not an optimization failure.
    expect_bypass: bool = False
    # Paths the model is allowed to modify; everything else is oracle-owned.
    mutable: tuple[str, ...] = ()


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _pad(lines: int = 40) -> str:
    return "".join(f"# fixture padding line {i}\n" for i in range(lines))


def _ignored_fixture_rel(rel: str) -> bool:
    return (
        rel.startswith((".asep/", ".opencode/", ".git/", ".pytest_cache/"))
        or "__pycache__" in rel
        or rel.endswith(".pyc")
    )


def _snapshot_oracle_fixtures(task_root: Path, oracle_root: Path, mutable: tuple[str, ...]) -> None:
    """Copy oracle-owned files outside the model's writable task scope (C05)."""
    for path in sorted(task_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(task_root).as_posix()
        if _ignored_fixture_rel(rel) or rel in mutable:
            continue
        dest = oracle_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)


def _oracle_modified(task_root: Path, oracle_root: Path) -> list[str]:
    """Oracle-owned files changed or deleted by the model, if any."""
    modified: list[str] = []
    for path in sorted(oracle_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(oracle_root).as_posix()
        live = task_root / rel
        if not live.is_file() or live.read_bytes() != path.read_bytes():
            modified.append(rel)
    return modified


def _oracle_exec_dir(task_root: Path, oracle_root: Path, mutable: tuple[str, ...]) -> Path:
    """Fresh dir: model-owned files + authoritative oracle copies."""
    exec_dir = Path(tempfile.mkdtemp(prefix="asep-oracle-run-"))
    for rel in mutable:
        src = task_root / rel
        if src.is_file():
            dest = exec_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    for path in oracle_root.rglob("*"):
        if path.is_file():
            dest = exec_dir / path.relative_to(oracle_root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    return exec_dir


def _run_pytest_oracle(
    root: Path, target: str, oracle_root: Path | None, mutable: tuple[str, ...]
) -> bool:
    """Independent oracle: run the authoritative tests in a subprocess.

    When a snapshot is supplied, tests come from outside the model's writable
    scope and only `mutable` files are taken from the task directory. A
    subprocess, temp dir and timeout bound resources but are NOT a security
    sandbox; isolation is therefore never inferred from them (C05).
    """
    exec_dir = root if oracle_root is None else _oracle_exec_dir(root, oracle_root, mutable)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(exec_dir),
        "PYTHONPATH": str(exec_dir),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", target],
            cwd=exec_dir,
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        if exec_dir is not root:
            shutil.rmtree(exec_dir, ignore_errors=True)
    return proc.returncode == 0


# -- repository exploration ---------------------------------------------------


def _build_explore(root: Path) -> None:
    _write(root, "pkg/__init__.py", "")
    _write(
        root,
        "pkg/pricing.py",
        "def calculate_discount(price, pct):\n    return price * (1 - pct / 100)\n" + _pad(),
    )
    _write(
        root,
        "pkg/discount_notes.py",
        "# Notes only: calculate_discount is discussed in pricing.py.\n"
        "TOPIC = 'discounts'\n" + _pad(),
    )
    _write(root, "pkg/reporting.py", "def render_report(rows):\n    return str(rows)\n")


def _oracle_explore(_root: Path, text: str, _oracle_root: Path | None) -> bool:
    return "pkg/pricing.py" in text and "calculate_discount" in text


def _oracle_compile(_root: Path, text: str, _oracle_root: Path | None) -> bool:
    return "pkg/pricing.py" in text and "calculate_discount" in text


# -- bug diagnosis and repair ---------------------------------------------------


def _build_repair(root: Path) -> None:
    _write(
        root,
        "calc.py",
        "def total_price(items):\n"
        "    return sum(items) - 1  # BUG: off by one\n\n"
        "def count_items(items):\n"
        "    return len(items)\n",
    )
    _write(
        root,
        "test_calc.py",
        "from calc import count_items, total_price\n\n"
        "def test_total():\n    assert total_price([10, 20]) == 30\n\n"
        "def test_total_empty():\n    assert total_price([]) == 0\n\n"
        "def test_count():\n    assert count_items([1, 2, 3]) == 3\n",
    )


def _golden_repair(root: Path) -> str:
    _write(
        root,
        "calc.py",
        "def total_price(items):\n"
        "    return sum(items)\n\n"
        "def count_items(items):\n"
        "    return len(items)\n",
    )
    return "fixed"


# -- multi-file implementation ---------------------------------------------------


def _build_implement(root: Path) -> None:
    _write(root, "conftest.py", "")
    _write(root, "shop/__init__.py", "")
    _write(root, "shop/tax.py", "def tax_for(amount):\n    return None  # TODO\n")
    _write(
        root,
        "shop/cart.py",
        "from shop.tax import tax_for\n\n"
        "def subtotal(items):\n"
        "    return None  # TODO\n\n"
        "def total(items):\n"
        "    sub = subtotal(items)\n"
        "    return sub + tax_for(sub)\n",
    )
    _write(
        root,
        "tests/test_shop.py",
        "from shop.cart import subtotal, total\n"
        "from shop.tax import tax_for\n\n"
        "def test_subtotal():\n    assert subtotal([10, 20]) == 30\n\n"
        "def test_tax():\n    assert tax_for(100) == 10\n\n"
        "def test_total():\n    assert total([100]) == 110\n",
    )


def _golden_implement(root: Path) -> str:
    _write(root, "shop/tax.py", "def tax_for(amount):\n    return amount // 10\n")
    _write(
        root,
        "shop/cart.py",
        "from shop.tax import tax_for\n\n"
        "def subtotal(items):\n"
        "    return sum(items)\n\n"
        "def total(items):\n"
        "    sub = subtotal(items)\n"
        "    return sub + tax_for(sub)\n",
    )
    return "done"


# -- test failure investigation ---------------------------------------------------


def _build_alloc(root: Path) -> None:
    pad = "\n".join(f"def test_pad_{i:02d}():\n    assert True\n" for i in range(40))
    _write(root, "test_alloc.py", pad + "\ndef test_alloc():\n    assert 112 == 128\n")


def _oracle_investigate(_root: Path, text: str, _oracle_root: Path | None) -> bool:
    return "test_alloc.py" in text and "112" in text


# -- long-running context recovery ---------------------------------------------------


def _build_recover(root: Path) -> None:
    pad = "\n".join(f"def test_pad_{i:02d}():\n    assert True\n" for i in range(60))
    _write(
        root,
        "test_suite.py",
        "def test_zebra_quota_marker():\n    assert True\n\n"
        + pad
        + "\n\ndef test_final_check():\n    assert 1 == 2\n",
    )


def _oracle_recover(_root: Path, text: str, _oracle_root: Path | None) -> bool:
    return "test_zebra_quota_marker" in text


TASKS: tuple[Task, ...] = (
    Task(
        task_id="explore-components",
        family="repository_exploration",
        prompt=(
            "Explore this repository to find which file defines the function that "
            "calculates percentage discounts. Reply with exactly "
            "'<relpath>: <function_name>' and nothing else."
        ),
        build=_build_explore,
        oracle=_oracle_explore,
        golden=lambda _r: "pkg/pricing.py: calculate_discount",
        representative=True,
        optimization_targets=("tool_output_reduction",),
        expect_bypass=True,
    ),
    Task(
        task_id="compile-context",
        family="repository_exploration",
        prompt=(
            "Run exactly: python3 -m asep context --query calculate_discount "
            "--workspace . Then reply with exactly '<relpath>: <function_name>' "
            "for the definition, and nothing else."
        ),
        build=_build_explore,
        oracle=_oracle_compile,
        golden=lambda _r: "pkg/pricing.py: calculate_discount",
        representative=True,
        optimization_targets=("context_compilation",),
    ),
    Task(
        task_id="repair-bug",
        family="bug_diagnosis_and_repair",
        prompt=(
            "This project has a failing test in test_calc.py. Run "
            "python3 -m pytest -q test_calc.py to reproduce, diagnose the bug in "
            "calc.py, and fix calc.py so the tests pass. Reply with the word fixed."
        ),
        build=_build_repair,
        oracle=lambda r, _t, o: _run_pytest_oracle(r, "test_calc.py", o, ("calc.py",)),
        golden=_golden_repair,
        representative=True,
        optimization_targets=("tool_output_reduction",),
        mutable=("calc.py",),
    ),
    Task(
        task_id="implement-multi",
        family="multi_file_implementation",
        prompt=(
            "Implement the TODO functions in shop/tax.py and shop/cart.py so that "
            "python3 -m pytest -q tests/test_shop.py passes (10% tax; cart.total "
            "combines subtotal and tax). Reply with the word done."
        ),
        build=_build_implement,
        oracle=lambda r, _t, o: _run_pytest_oracle(
            r, "tests/test_shop.py", o, ("shop/tax.py", "shop/cart.py")
        ),
        golden=_golden_implement,
        representative=True,
        optimization_targets=("tool_output_reduction",),
        mutable=("shop/tax.py", "shop/cart.py"),
    ),
    Task(
        task_id="investigate-failure",
        family="test_failure_investigation",
        prompt=(
            "Use your bash tool to run exactly: python3 -m pytest -v test_alloc.py . "
            "Then reply with only the failing test id and its exact assertion line "
            "from the output, and nothing else."
        ),
        build=_build_alloc,
        oracle=_oracle_investigate,
        golden=lambda _r: "FAILED test_alloc.py::test_alloc - assert 112 == 128",
        representative=True,
        optimization_targets=("tool_output_reduction",),
    ),
    Task(
        task_id="recover-evidence",
        family="long_running_context_recovery",
        prompt=(
            "Use your bash tool to run exactly: python3 -m pytest -v test_suite.py . "
            "The tool output may be reduced by a context filter. Reply with the exact "
            "name of the passed test whose name contains 'zebra_quota'. If the output "
            "was reduced, use the recovery reference printed in it with the ASEP CLI "
            "(python3 -m asep recover <ref> --workspace .) to retrieve the original "
            "output first, then answer. Reply with only the test name."
        ),
        build=_build_recover,
        oracle=_oracle_recover,
        golden=lambda _r: "test_zebra_quota_marker",
        representative=True,
        optimization_targets=("tool_output_reduction", "recovery"),
    ),
)


# ---------------------------------------------------------------------------
# Run records, usage parsing, environment fingerprints (B07.2/B07.3)
# ---------------------------------------------------------------------------


@dataclass
class RunRecord:
    task_id: str
    arm: str  # native | asep
    trial: int
    correct: bool
    total_tokens: int | None
    coverage_events: int
    missing_events: int
    tool_calls: int
    wall_s: float
    error: str = ""
    env_fingerprint: str = ""
    fixture_hash: str = ""
    usage_complete: bool = False
    stream_complete: bool = True  # observed event stream vs truncated/interrupted
    token_semantics_verified: bool | None = None  # versioned provider evidence
    arm_config: str = ""  # baseline | asep-plugin; "" = no evidence
    isolated: bool | None = None  # None = unknown evidence, never assumed
    oracle_intact: bool | None = None  # authoritative fixture unchanged
    optimization_evidence: tuple[tuple[str, str], ...] = ()  # (mechanism, state)
    interrupted: bool = False
    synthetic: bool = False
    order_index: int = 0


@dataclass(frozen=True)
class ParsedStream:
    events: list[UsageEvent]
    tool_calls: int
    final_text: str
    malformed_events: int = 0
    truncated: bool = False

    @property
    def complete(self) -> bool:
        return not self.truncated and self.malformed_events == 0


def parse_opencode_stream(stdout: str, run_id: str) -> ParsedStream:
    """Parse an opencode `--format json` stream, keeping completeness evidence.

    Missing or malformed token totals become provenance="unavailable"
    (missing), never measured zero. Breakdowns follow
    OPENCODE_TOKEN_SEMANTICS. Duplicate provider events (same part id)
    are deduplicated downstream by aggregate_attempts. A line that starts
    like JSON but does not parse, or a final line without a newline, marks
    the stream as partially observed instead of silently dropping data.
    """
    events: list[UsageEvent] = []
    tool_calls = 0
    texts: list[str] = []
    step = 0
    malformed = 0
    lines = stdout.splitlines()
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            malformed += 1
            continue
        part = obj.get("part") or {}
        if not isinstance(part, dict):
            part = {}
        if obj.get("type") == "tool_use":
            tool_calls += 1
        elif obj.get("type") == "text":
            texts.append(str(part.get("text") or ""))
        elif obj.get("type") == "step_finish":
            session = str(obj.get("sessionID") or "ses")
            part_id = part.get("id") or part.get("messageID")
            request_id = f"{session}:{part_id}" if part_id else f"{session}-{step}"
            step += 1
            tokens = part.get("tokens")
            if not isinstance(tokens, dict):
                events.append(
                    UsageEvent(
                        provider="opencode",
                        request_id=request_id,
                        attempt_id=run_id,
                        provenance="unavailable",
                        outcome="unknown",
                    )
                )
                continue
            input_tokens = _nonneg_int(tokens.get("input"))
            output_tokens = _nonneg_int(tokens.get("output"))
            if input_tokens is None or output_tokens is None:
                events.append(
                    UsageEvent(
                        provider="opencode",
                        request_id=request_id,
                        attempt_id=run_id,
                        provenance="unavailable",
                        outcome="unknown",
                    )
                )
                continue
            cache_raw = tokens.get("cache")
            if cache_raw is None:
                cache: dict[str, Any] = {}
            elif isinstance(cache_raw, dict):
                cache = cache_raw
            else:
                events.append(
                    UsageEvent(
                        provider="opencode",
                        request_id=request_id,
                        attempt_id=run_id,
                        provenance="unavailable",
                        outcome="unknown",
                    )
                )
                continue
            cache_read = _nonneg_int(cache.get("read")) if "read" in cache else 0
            cache_write = _nonneg_int(cache.get("write")) if "write" in cache else 0
            reasoning = _nonneg_int(tokens.get("reasoning")) if "reasoning" in tokens else 0
            if cache_read is None or cache_write is None or reasoning is None:
                # Present but malformed breakdown: the event is unavailable,
                # never silently zeroed (C06).
                events.append(
                    UsageEvent(
                        provider="opencode",
                        request_id=request_id,
                        attempt_id=run_id,
                        provenance="unavailable",
                        outcome="unknown",
                    )
                )
                continue
            # Cache creation is part of the input total (see semantics
            # table); record it as a subset breakdown rather than adding
            # it again. core.UsageEvent has no cache-write field, so the
            # validated subset relationship is what prevents double count.
            _ = cache_write
            events.append(
                UsageEvent(
                    provider="opencode",
                    request_id=request_id,
                    attempt_id=run_id,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cached_input_tokens=cache_read,
                    reasoning_tokens=reasoning,
                    cached_subset_of_input=OPENCODE_TOKEN_SEMANTICS["input_total_includes_cache"],
                    reasoning_subset_of_output=OPENCODE_TOKEN_SEMANTICS[
                        "output_total_includes_reasoning"
                    ],
                    provenance="measured",
                )
            )
    final_text = texts[-1] if texts else ""
    truncated = bool(stdout) and not stdout.endswith("\n")
    return ParsedStream(
        events=events,
        tool_calls=tool_calls,
        final_text=final_text,
        malformed_events=malformed,
        truncated=truncated,
    )


def parse_opencode_events(stdout: str, run_id: str) -> tuple[list[UsageEvent], int, str]:
    """Compatibility wrapper returning (events, tool_calls, final_text)."""
    parsed = parse_opencode_stream(stdout, run_id)
    return parsed.events, parsed.tool_calls, parsed.final_text


def _env_fingerprint(model: str, harness_version: str, seed: int) -> str:
    cfg = Path.home() / ".config" / "opencode" / "opencode.json"
    cfg_hash = ""
    try:
        cfg_hash = hashlib.sha256(cfg.read_bytes()).hexdigest()
    except OSError:
        cfg_hash = ""
    payload = {
        "model": model,
        "harness_version": harness_version,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "opencode_config_sha256": cfg_hash,
        "seed": seed,
        # Cache conditions are part of the comparable environment, not an
        # uncontrolled difference between arms (C06).
        "cache_policy": os.environ.get("ASEP_EVAL_CACHE_POLICY", "fresh-workspace"),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _isolation_evidence() -> dict[str, object]:
    """Actual runtime capability, never a claim that a temp dir is isolation."""
    bwrap = shutil.which("bwrap")
    version = ""
    if bwrap:
        try:
            version = subprocess.run(
                [bwrap, "--version"], capture_output=True, text=True, timeout=5, check=False
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            version = ""
    return {
        "facility": "bubblewrap",
        "binary": bwrap,
        "available": bool(bwrap),
        "version": version or None,
        # Availability is not validation: no live run was authorized or
        # measured under this facility, so it is not used or claimed.
        "used": False,
        "basis": (
            "a subprocess with a temp dir and timeout shares the user account, "
            "filesystem and network; that is not a sandbox"
        ),
    }


def _fixture_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith((".asep/", ".opencode/", ".git/")) or "__pycache__" in rel:
            continue
        digest.update(rel.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _arm_order(seed: int, task_id: str, trial: int) -> tuple[str, str]:
    """Balanced arm order per (task, trial), reproducible from the seed."""
    rng = random.Random(zlib.crc32(f"{seed}:{task_id}:{trial}".encode()))
    arms = ["native", "asep"]
    rng.shuffle(arms)
    return arms[0], arms[1]


def install_asep_arm(workdir: Path) -> None:
    from asep.installer import install_harness

    result = install_harness(workdir, "opencode")
    if result.conflicts:
        raise RuntimeError(f"ASEP install conflicts: {result.conflicts}")
    config = {
        "plugins": [
            {
                "package": "./.opencode/plugins/asep",
                "options": {
                    "enabled": True,
                    "pythonCommand": sys.executable,
                    "snapshotOriginal": True,
                    "timeoutMs": 15000,
                },
            }
        ]
    }
    (workdir / "opencode.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _record_from_events(
    task: Task,
    arm: str,
    trial: int,
    *,
    events: list[UsageEvent],
    tool_calls: int,
    correct: bool,
    wall_s: float,
    error: str,
    env_fingerprint: str,
    fixture_hash: str,
    order_index: int,
    interrupted: bool = False,
    oracle_intact: bool | None = None,
    optimization_evidence: tuple[tuple[str, str], ...] = (),
    stream_complete: bool = True,
    token_semantics_verified: bool | None = None,
    arm_config: str = "",
) -> RunRecord:
    agg = aggregate_attempts(events)
    counted = agg.counted
    missing = agg.missing + (1 if counted == 0 and agg.missing == 0 else 0)
    return RunRecord(
        task_id=task.task_id,
        arm=arm,
        trial=trial,
        correct=correct,
        total_tokens=agg.total_tokens if counted else None,
        coverage_events=counted,
        missing_events=missing,
        tool_calls=tool_calls,
        wall_s=round(wall_s, 3),
        error=error,
        env_fingerprint=env_fingerprint,
        fixture_hash=fixture_hash,
        # A partial stream stays incomplete even when it contains some
        # measured token events (C06/D04).
        usage_complete=(stream_complete and not interrupted and counted > 0 and agg.missing == 0),
        stream_complete=stream_complete and not interrupted,
        token_semantics_verified=token_semantics_verified,
        arm_config=arm_config,
        isolated=None,  # subprocess + temp dir + timeout is not a sandbox
        oracle_intact=oracle_intact,
        optimization_evidence=optimization_evidence,
        interrupted=interrupted,
        order_index=order_index,
    )


def run_live(
    task: Task,
    arm: str,
    trial: int,
    model: str,
    *,
    env_fingerprint: str = "",
    order_index: int = 0,
    harness_version: str = "",
) -> RunRecord:
    tmp = Path(tempfile.mkdtemp(prefix=f"asep-eval-{task.task_id}-{arm}-"))
    oracle_root = Path(tempfile.mkdtemp(prefix=f"asep-oracle-{task.task_id}-{arm}-"))
    run_id = f"{task.task_id}-{arm}-{trial}"
    started = time.time()
    arm_config = "baseline"
    try:
        task.build(tmp)
        # Authoritative oracle fixtures live outside the model's writable
        # scope for the whole run (C05).
        _snapshot_oracle_fixtures(tmp, oracle_root, task.mutable)
        fixture_hash = _fixture_hash(tmp)
        if arm == "asep":
            install_asep_arm(tmp)
            arm_config = "asep-plugin"
        cmd = [
            "opencode",
            "--standalone",
            "run",
            "--archived",
            "--auto",
            "--format",
            "json",
            "-m",
            model,
            task.prompt,
        ]
        env = {
            **os.environ,
            "ASEP_EVAL_ARM": arm,
            # Evaluation evidence only; identical for both arms.
            "ASEP_EVAL_RECORD_DECISIONS": "1",
        }
        try:
            proc = subprocess.run(
                cmd,
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_S,
                check=False,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            # Interrupted subprocess output can arrive as bytes: preserve every
            # observed event instead of discarding partial telemetry (D04).
            raw = exc.stdout if exc.stdout is not None else exc.output
            if isinstance(raw, bytes):
                partial = raw.decode("utf-8", errors="replace")
            elif isinstance(raw, str):
                partial = raw
            else:
                partial = ""
            parsed = parse_opencode_stream(partial, run_id)
            semantics = validate_token_semantics(parsed.events, harness_version)
            modified = _oracle_modified(tmp, oracle_root)
            return _record_from_events(
                task,
                arm,
                trial,
                events=parsed.events,
                tool_calls=parsed.tool_calls,
                correct=False,
                wall_s=time.time() - started,
                error=f"timeout after partial stream ({len(parsed.events)} usage events)"
                + (f"; oracle fixture modified: {modified}" if modified else ""),
                env_fingerprint=env_fingerprint,
                fixture_hash=fixture_hash,
                order_index=order_index,
                interrupted=True,
                oracle_intact=not modified,
                optimization_evidence=_optimization_evidence(
                    arm, partial, tmp, tool_calls=parsed.tool_calls
                ),
                stream_complete=False,
                token_semantics_verified=semantics.verified,
                arm_config=arm_config,
            )
        wall = time.time() - started
        parsed = parse_opencode_stream(proc.stdout, run_id)
        semantics = validate_token_semantics(parsed.events, harness_version)
        modified = _oracle_modified(tmp, oracle_root)
        oracle_intact = not modified
        correct = (
            proc.returncode == 0
            and oracle_intact
            and task.oracle(tmp, parsed.final_text, oracle_root)
        )
        error = "" if proc.returncode == 0 else f"exit={proc.returncode}"
        if modified:
            error = (error + "; " if error else "") + f"oracle fixture modified: {modified}"
        return _record_from_events(
            task,
            arm,
            trial,
            events=parsed.events,
            tool_calls=parsed.tool_calls,
            correct=correct,
            wall_s=wall,
            error=error,
            env_fingerprint=env_fingerprint,
            fixture_hash=fixture_hash,
            order_index=order_index,
            oracle_intact=oracle_intact,
            optimization_evidence=_optimization_evidence(
                arm, proc.stdout, tmp, tool_calls=parsed.tool_calls
            ),
            stream_complete=parsed.complete,
            token_semantics_verified=semantics.verified,
            arm_config=arm_config,
        )
    except (OSError, RuntimeError) as exc:
        return RunRecord(
            task_id=task.task_id,
            arm=arm,
            trial=trial,
            correct=False,
            total_tokens=None,
            coverage_events=0,
            missing_events=1,
            tool_calls=0,
            wall_s=round(time.time() - started, 3),
            error=str(exc)[:300],
            env_fingerprint=env_fingerprint,
            usage_complete=False,
            stream_complete=False,
            arm_config=arm_config,
            isolated=None,
            order_index=order_index,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(oracle_root, ignore_errors=True)


_BYPASS_REASONS = (
    "small output bypass",
    "unsupported",
    "no net benefit",
    "sensitive",
    "recovery unavailable",
    "format",
)


def _blob_digest(ref: object) -> str | None:
    if isinstance(ref, str):
        match = re.fullmatch(r"blob:([0-9a-f]{64})", ref)
        if match:
            return match.group(1)
    return None


def _optimization_evidence(
    arm: str, stdout: str, workspace: Path, *, tool_calls: int = 0
) -> tuple[tuple[str, str], ...]:
    """Per-mechanism state from recorded decisions, never a binary guess.

    States: verified (transformation exercised and its effect checked),
    bypass_intentional (admission correctly declined), unavailable (the
    mechanism could not run), failure (it ran and produced invalid
    evidence), unknown (no evidence either way). A correct bypass is not a
    failure, and one mechanism's state is never generalized to another (D05).
    """
    if arm != "asep":
        return ()
    precedence = {
        "unknown": 1,
        "unavailable": 2,
        "bypass_intentional": 3,
        "verified": 4,
        "failure": 5,
    }
    states: dict[str, str] = {}

    def note(mechanism: str, state: str) -> None:
        current = states.get(mechanism)
        if current is None or precedence[state] > precedence[current]:
            states[mechanism] = state

    store = None
    events: list[dict[str, object]] = []
    try:
        from asep.storage import WorkspaceStore

        store = WorkspaceStore(workspace)
        events = store.list_usage_events(kind="optimization")
    except Exception:  # noqa: BLE001 - unreadable evidence is not a pass
        store = None
    for event in events:
        mechanism = str(event.get("mechanism") or "")
        if mechanism == "context_compilation":
            items = event.get("items")
            note(mechanism, "verified" if isinstance(items, int) and items > 0 else "unknown")
        elif mechanism == "tool_output_reduction":
            action = str(event.get("action") or "")
            diagnostics = " ".join(str(d) for d in event.get("diagnostics") or ())
            recover_ref = event.get("recover_ref")
            if action == "transform":
                digest = _blob_digest(recover_ref)
                if store is not None and digest and store.get_blob(digest) is not None:
                    note(mechanism, "verified")
                    note("recovery", "verified")
                else:
                    note(mechanism, "failure")
                    if recover_ref:
                        note("recovery", "failure")
            elif action == "pass":
                if "retention failed" in diagnostics:
                    note(mechanism, "failure")
                elif any(reason in diagnostics for reason in _BYPASS_REASONS):
                    note(mechanism, "bypass_intentional")
                else:
                    note(mechanism, "unknown")
    if not states:
        # A marker alone can be echoed: only a retained, verifiable original
        # proves transformation. No decision log and no marker is unknown,
        # unless tool calls happened and the plugin never produced evidence.
        digests = re.findall(r"ref=blob:([0-9a-f]{64})", stdout)
        if "asep-filtered:" in stdout and digests:
            if store is not None and any(store.get_blob(d) is not None for d in digests):
                note("tool_output_reduction", "verified")
            else:
                note("tool_output_reduction", "failure")
        elif tool_calls > 0:
            note("tool_output_reduction", "unavailable")
        else:
            note("tool_output_reduction", "unknown")
    return tuple(sorted(states.items()))


def _optimization_predicate(records: list[RunRecord]) -> bool | None:
    """Whether the targeted mechanisms were actually exercised where applicable."""
    asep_runs = [r for r in records if r.arm == "asep" and not r.synthetic]
    if not asep_runs:
        return None
    all_states = [(m, s) for r in asep_runs for m, s in r.optimization_evidence]
    if any(state == "failure" for _mechanism, state in all_states):
        return False
    task_by_id = {t.task_id: t for t in TASKS}
    for task in TASKS:
        runs = [r for r in asep_runs if r.task_id == task.task_id]
        if not runs:
            return None
        if task.expect_bypass:
            if not any(
                dict(r.optimization_evidence).get("tool_output_reduction") == "bypass_intentional"
                for r in runs
            ):
                return None
            continue
        for target in task.optimization_targets:
            if not any(dict(r.optimization_evidence).get(target) == "verified" for r in runs):
                return None
    covered = {m for m, s in all_states if s == "verified"}
    required = {
        target for task in TASKS if not task.expect_bypass for target in task.optimization_targets
    }
    if not required <= covered:
        return None
    for run in asep_runs:
        task = task_by_id.get(run.task_id)
        if task is None or task.expect_bypass:
            continue
        evidence = dict(run.optimization_evidence)
        if any(evidence.get(target) != "verified" for target in task.optimization_targets):
            return None  # unavailable/unknown/bypass on an applicable run blocks
    return True


@dataclass
class ArmSummary:
    scheduled: int = 0
    accepted: int = 0
    total_tokens: int = 0  # observed sum, possibly including partial streams
    complete_tokens: int = 0
    partial_tokens: int = 0
    missing_token_runs: int = 0
    tool_calls: int = 0
    wall_s_total: float = 0.0
    tokens_per_accepted: float | None = None
    coverage: float = 0.0
    usage_complete: bool = False

    @classmethod
    def from_records(cls, records: list[RunRecord]) -> ArmSummary:
        total = sum(r.total_tokens or 0 for r in records)
        accepted = sum(1 for r in records if r.correct)
        complete = [r for r in records if r.usage_complete and r.total_tokens is not None]
        complete_tokens = sum(r.total_tokens or 0 for r in complete)
        usage_complete = bool(records) and len(complete) == len(records)
        return cls(
            scheduled=len(records),
            accepted=accepted,
            total_tokens=total,
            complete_tokens=complete_tokens,
            partial_tokens=total - complete_tokens,
            missing_token_runs=sum(1 for r in records if r.total_tokens is None),
            tool_calls=sum(r.tool_calls for r in records),
            wall_s_total=round(sum(r.wall_s for r in records), 3),
            # An incomplete total is never reported as measured consumption.
            tokens_per_accepted=(
                tokens_per_accepted(float(total), accepted) if usage_complete else None
            ),
            coverage=(len(complete) / len(records)) if records else 0.0,
            usage_complete=usage_complete,
        )


def _tri(value: bool | None) -> str:
    return "unknown" if value is None else ("ok" if value else "violated")


def _paired_saving_ci(
    records: list[RunRecord], *, seed: int, iterations: int = 2000
) -> tuple[float, float] | None:
    """Deterministic stratified paired bootstrap for the primary objective.

    The objective is total attributable tokens (failed attempts included)
    divided by accepted completed tasks, per arm, and the relative
    difference between arms. Matched (task, trial) pairs are resampled with
    replacement inside each workload stratum, preserving stratum sizes, and
    both arms of a sampled pair move together. Returns None when usage is
    incomplete or there is not enough within-stratum evidence: a positive
    point estimate alone is never uncertainty.
    """
    pairs: dict[tuple[str, int], dict[str, RunRecord]] = {}
    for r in records:
        pairs.setdefault((r.task_id, r.trial), {})[r.arm] = r
    strata: dict[str, list[tuple[int, int, bool, bool]]] = {}
    for _key, arms in sorted(pairs.items()):
        if set(arms) != {"native", "asep"}:
            return None
        native_run, asep_run = arms["native"], arms["asep"]
        if (
            native_run.total_tokens is None
            or asep_run.total_tokens is None
            or not native_run.usage_complete
            or not asep_run.usage_complete
        ):
            return None
        strata.setdefault(native_run.task_id, []).append(
            (
                native_run.total_tokens,
                asep_run.total_tokens,
                native_run.correct,
                asep_run.correct,
            )
        )
    total_pairs = sum(len(pool) for pool in strata.values())
    if total_pairs < 5:
        return None
    # One pair per stratum has no within-stratum variation: a bootstrap there
    # would report zero width and call a point estimate significant.
    if any(len(pool) < 2 for pool in strata.values()):
        return None
    rng = random.Random(seed)
    estimates: list[float] = []
    undefined = 0
    for _ in range(iterations):
        sample: list[tuple[int, int, bool, bool]] = []
        for task_id in sorted(strata):
            pool = strata[task_id]
            sample.extend(pool[rng.randrange(len(pool))] for _ in range(len(pool)))
        native_tokens = sum(p[0] for p in sample)
        asep_tokens = sum(p[1] for p in sample)
        native_accepted = sum(1 for p in sample if p[2])
        asep_accepted = sum(1 for p in sample if p[3])
        if native_accepted == 0 or asep_accepted == 0:
            undefined += 1  # zero accepted tasks: ratio is undefined, never 0
            continue
        native_ratio = native_tokens / native_accepted
        if native_ratio <= 0:
            undefined += 1
            continue
        asep_ratio = asep_tokens / asep_accepted
        estimates.append(1.0 - asep_ratio / native_ratio)
    if len(estimates) < max(5, iterations // 2):
        return None  # too many undefined samples: no fabricated interval
    estimates.sort()
    return (
        estimates[int(0.025 * len(estimates))],
        estimates[min(len(estimates) - 1, int(0.975 * len(estimates)))],
    )


def _mean_pair_saving(records: list[RunRecord]) -> float | None:
    """Secondary descriptive metric: mean per-pair percentage saving."""
    pairs: dict[tuple[str, int], dict[str, RunRecord]] = {}
    for r in records:
        pairs.setdefault((r.task_id, r.trial), {})[r.arm] = r
    diffs: list[float] = []
    for _key, arms in sorted(pairs.items()):
        if set(arms) != {"native", "asep"}:
            continue
        native_run, asep_run = arms["native"], arms["asep"]
        if (
            native_run.total_tokens is None
            or asep_run.total_tokens is None
            or not native_run.usage_complete
            or not asep_run.usage_complete
            or native_run.total_tokens <= 0
        ):
            continue
        diffs.append((native_run.total_tokens - asep_run.total_tokens) / native_run.total_tokens)
    return sum(diffs) / len(diffs) if diffs else None


def build_report(
    records: list[RunRecord],
    *,
    model: str,
    mode: str,
    harness_version: str,
    planned_pairs: set[tuple[str, int]] | None = None,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Report whose predicates are all derived from recorded evidence."""
    known_tasks = {t.task_id for t in TASKS}
    tasks: dict[str, Any] = {}
    for task in TASKS:
        native = ArmSummary.from_records(
            [r for r in records if r.task_id == task.task_id and r.arm == "native"]
        )
        asep = ArmSummary.from_records(
            [r for r in records if r.task_id == task.task_id and r.arm == "asep"]
        )
        tasks[task.task_id] = {
            "family": task.family,
            "representative": task.representative,
            "native": asdict(native),
            "asep": asdict(asep),
            "saving": saving(native.tokens_per_accepted, asep.tokens_per_accepted),
        }
    native_all = ArmSummary.from_records([r for r in records if r.arm == "native"])
    asep_all = ArmSummary.from_records([r for r in records if r.arm == "asep"])
    overall_saving = saving(native_all.tokens_per_accepted, asep_all.tokens_per_accepted)

    semantics_flags = [r.token_semantics_verified for r in records if not r.synthetic]
    if any(flag is False for flag in semantics_flags):
        token_semantics: bool | None = False
    elif semantics_flags and all(flag is True for flag in semantics_flags):
        token_semantics = True
    else:
        token_semantics = None
    coverage_complete = (
        bool(records)
        and native_all.coverage == 1.0
        and asep_all.coverage == 1.0
        and (token_semantics is True or not semantics_flags)
    )

    # Schedule validation against the planned pairs, not only the records
    # that happened to arrive (C06).
    observed: dict[tuple[str, int], list[RunRecord]] = {}
    for r in records:
        observed.setdefault((r.task_id, r.trial), []).append(r)
    unknown_tasks = sorted({r.task_id for r in records} - known_tasks)
    duplicate_pairs = sorted(
        key for key, group in observed.items() if len(group) != len({r.arm for r in group})
    )
    malformed_pairs = sorted(
        key for key, group in observed.items() if sorted(r.arm for r in group) != ["asep", "native"]
    )
    plan_known = planned_pairs is not None
    complete_observed = {
        key for key, group in observed.items() if sorted(r.arm for r in group) == ["asep", "native"]
    }
    missing_pairs = sorted(planned_pairs - complete_observed) if plan_known else []
    unexpected_pairs = sorted(set(observed) - planned_pairs) if plan_known else []
    pairs_matched = (
        plan_known
        and bool(observed)
        and not unknown_tasks
        and not duplicate_pairs
        and not malformed_pairs
        and not missing_pairs
        and not unexpected_pairs
    )
    fixture_match: bool | None
    if not observed or not all(r.fixture_hash for r in records):
        fixture_match = None
    else:
        fixture_match = all(
            len({r.fixture_hash for r in group}) == 1 for group in observed.values()
        )
    fingerprints = {r.env_fingerprint for r in records if r.env_fingerprint}
    env_complete = bool(records) and all(r.env_fingerprint for r in records)
    env_match: bool | None = (len(fingerprints) == 1) if env_complete else None

    # Configuration equivalence: within each matched pair the two arms must
    # share fixture and environment, differing only by the ASEP plugin (D04).
    config_evidence = [r.arm_config for r in records]
    if not records or any(not value for value in config_evidence):
        configuration_equivalent: bool | None = None
    else:
        config_mismatch = False
        config_incomplete = False
        for group in observed.values():
            by_arm = {r.arm: r for r in group}
            if set(by_arm) != {"native", "asep"}:
                config_incomplete = True
                continue
            native_run, asep_run = by_arm["native"], by_arm["asep"]
            if native_run.arm_config != "baseline" or asep_run.arm_config != "asep-plugin":
                config_mismatch = True
            if native_run.fixture_hash != asep_run.fixture_hash:
                config_mismatch = True
            if native_run.env_fingerprint != asep_run.env_fingerprint:
                config_mismatch = True
        configuration_equivalent = (
            False if config_mismatch else (None if config_incomplete else True)
        )

    oracle_flags = [r.oracle_intact for r in records if not r.synthetic]
    if any(flag is False for flag in oracle_flags):
        oracle_intact: bool | None = False
    elif oracle_flags and all(flag is True for flag in oracle_flags):
        oracle_intact = True
    else:
        oracle_intact = None

    optimization_exercised = _optimization_predicate(records)

    any_synthetic = any(r.synthetic for r in records) or mode == "dry-run"
    explicit_integrity_violation = bool(
        unknown_tasks
        or duplicate_pairs
        or malformed_pairs
        or unexpected_pairs
        or fixture_match is False
        or env_match is False
        or oracle_intact is False
    )
    if any_synthetic or explicit_integrity_violation:
        integrity: bool | None = False
    elif not plan_known or not pairs_matched or not env_complete or oracle_intact is not True:
        integrity = None
    else:
        integrity = True

    if native_all.scheduled and asep_all.scheduled:
        correctness: bool | None = (
            asep_all.accepted / asep_all.scheduled >= native_all.accepted / native_all.scheduled
        )
    else:
        correctness = None

    # Aggregate correctness can hide a single regressed workload: keep both.
    per_task_rates = [
        (
            t.task_id,
            tasks[t.task_id]["native"]["accepted"] / tasks[t.task_id]["native"]["scheduled"],
            tasks[t.task_id]["asep"]["accepted"] / tasks[t.task_id]["asep"]["scheduled"],
        )
        for t in TASKS
        if tasks[t.task_id]["native"]["scheduled"] and tasks[t.task_id]["asep"]["scheduled"]
    ]
    regressed_tasks = [
        task_id for task_id, native_rate, asep_rate in per_task_rates if asep_rate < native_rate
    ]
    per_workload_correctness: bool | None = (
        not regressed_tasks if len(per_task_rates) == len(TASKS) else None
    )

    if records and any(r.isolated is False for r in records):
        security: bool | None = False
    elif records and all(r.isolated is True for r in records):
        security = True
    else:
        # A subprocess in a temp dir is not a sandbox: unknown, never ok.
        security = None

    saving_ci = _paired_saving_ci(records, seed=seed)
    uncertainty_ok = saving_ci is not None and saving_ci[0] > 0

    strata_complete = all(
        tasks[t.task_id]["native"]["scheduled"] > 0 and tasks[t.task_id]["asep"]["scheduled"] > 0
        for t in TASKS
    )
    secondary: bool | None = True if strata_complete else (False if records else None)

    raw_eligibility = evaluate_eligibility(
        integrity_ok=integrity is True,
        correctness_ok=correctness is True and per_workload_correctness is True,
        security_ok=security is True,
        demonstrated_saving=overall_saving,
        coverage_complete=coverage_complete,
        secondary_ok=secondary is True,
    )
    explicit_violation = (
        integrity is False
        or correctness is False
        or per_workload_correctness is False
        or security is False
    )
    # Missing evidence is EXPERIMENTAL, never a hard rejection and never PASS.
    eligibility = (
        raw_eligibility if raw_eligibility != "rejected" or explicit_violation else "experimental"
    )

    per_task_trials = [
        len([r for r in records if r.task_id == t.task_id and r.arm == arm])
        for t in TASKS
        for arm in ("native", "asep")
    ]
    min_trials = min(per_task_trials) if per_task_trials else 0
    small_n = min_trials < 3
    per_task_savings = [v["saving"] for v in tasks.values() if isinstance(v["saving"], float)]

    blockers: list[str] = []
    if any_synthetic:
        blockers.append("synthetic_data")
    if small_n:
        blockers.append("pilot_scale_sample")
    hard_predicates: dict[str, bool | None] = {
        "integrity": integrity,
        "correctness_aggregate": correctness,
        "correctness_per_workload": per_workload_correctness,
        "security": security,
        "optimization_exercised": optimization_exercised,
        "token_semantics": token_semantics,
        "configuration_equivalent": configuration_equivalent,
        "uncertainty": (True if uncertainty_ok else (False if saving_ci is not None else None)),
    }
    if any(value is not True for value in hard_predicates.values()):
        blockers.append("missing_hard_constraint_evidence")
    if token_semantics is not True and semantics_flags:
        blockers.append("unverified_token_semantics")
    if configuration_equivalent is False:
        blockers.append("configuration_mismatch")
    if not coverage_complete:
        blockers.append("incomplete_usage")
    if not pairs_matched:
        blockers.append("unmatched_pairs")
    if not all(t.representative for t in TASKS):
        blockers.append("unrepresentative_workloads")
    if correctness is False:
        blockers.append("correctness_regression")
    if per_workload_correctness is False:
        blockers.append("per_workload_regression")
    if optimization_exercised is False:
        blockers.append("optimization_not_exercised")
    if saving_ci is None or saving_ci[0] <= 0:
        blockers.append("uncertain_saving")
    if overall_saving is None or overall_saving <= 0:
        blockers.append("no_demonstrated_token_reduction")

    conclusion = (
        "pilot-scale sample: no statistical significance claimed"
        if small_n
        else "multi-trial paired sample; see per-task strata before claiming eligibility"
    )
    uncertainty_tri: bool | None = (
        True if uncertainty_ok else (False if saving_ci is not None else None)
    )
    return {
        "kind": "asep-paired-evaluation",
        "mode": mode,
        "model": model,
        "harness_version": harness_version,
        "runtime": {
            "harness_version": harness_version,
            "harness_version_known": bool(harness_version)
            and harness_version != "opencode unavailable",
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "isolation": _isolation_evidence(),
        },
        "token_semantics": {
            **OPENCODE_TOKEN_SEMANTICS,
            "harness_version": harness_version,
            "verified_against_harness": harness_version if token_semantics is True else None,
            "verification": _tri(token_semantics),
            "note": (
                "opencode --format json step_finish part.tokens; input/output are "
                "totals that include their recorded subsets. Subset relationships "
                "count as validated only from versioned observed events (D04); "
                "otherwise totals stay unverified."
            ),
        },
        "schedule": {
            "planned_pairs": [list(k) for k in sorted(planned_pairs)] if plan_known else None,
            "observed_pairs": [list(k) for k in sorted(observed)],
            "missing_pairs": [list(k) for k in missing_pairs],
            "unexpected_pairs": [list(k) for k in unexpected_pairs],
            "duplicate_pairs": [list(k) for k in duplicate_pairs],
            "malformed_pairs": [list(k) for k in malformed_pairs],
            "unknown_task_ids": unknown_tasks,
            "seed": seed,
        },
        "tasks": tasks,
        "records": [asdict(r) for r in records],
        "overall": {
            "native": asdict(native_all),
            "asep": asdict(asep_all),
            "saving": overall_saving,
            "eligibility": eligibility,
            "coverage_complete": coverage_complete,
            "predicates": {
                "integrity": _tri(integrity),
                "correctness": _tri(correctness),
                "per_workload_correctness": _tri(per_workload_correctness),
                "security": _tri(security),
                "secondary": _tri(secondary),
                "optimization_exercised": _tri(optimization_exercised),
                "token_semantics": _tri(token_semantics),
                "configuration_equivalent": _tri(configuration_equivalent),
                "uncertainty": _tri(uncertainty_tri),
            },
            "pairs_matched": pairs_matched,
            "min_trials_per_task_arm": min_trials,
            "isolation": {
                "value": _tri(security),
                "basis": (
                    "a subprocess with a temp dir and timeout bounds resources but "
                    "shares the user account, filesystem and network; that is not a "
                    "security sandbox, so isolation is never inferred from it"
                ),
            },
        },
        "uncertainty": {
            "primary_objective": (
                "total attributable tokens (failed attempts included) / accepted "
                "completed tasks, per arm; relative difference"
            ),
            "per_task_saving": {k: v["saving"] for k, v in tasks.items()},
            "saving_range": (
                [min(per_task_savings), max(per_task_savings)] if per_task_savings else None
            ),
            "paired_bootstrap_ci95": list(saving_ci) if saving_ci is not None else None,
            "ci_lower_bound_positive": uncertainty_ok,
            # Descriptive only: never the basis for significance.
            "mean_per_pair_saving": _mean_pair_saving(records),
            "note": (
                "Point estimate is not a qualification: the paired bootstrap CI "
                "of the primary objective's lower bound must be positive, and no "
                "significance is claimed below 3 trials per task and arm."
            ),
        },
        "ac14_blockers": blockers,
        "conclusion": conclusion,
        # Every required predicate must be demonstrated, not assumed (B07/C06).
        "ac14": "EXPERIMENTAL" if blockers else "DEMONSTRATED",
    }


def _dry_run_records(seed: int = DEFAULT_SEED) -> list[RunRecord]:
    """Validate fixtures/oracles/aggregation without any model call."""
    records: list[RunRecord] = []
    tmp = Path(tempfile.mkdtemp(prefix="asep-eval-dry-"))
    order_index = 0
    try:
        for task in TASKS:
            pristine = tmp / f"{task.task_id}-pristine"
            pristine.mkdir()
            task.build(pristine)
            assert not task.oracle(pristine, "", None), task.task_id
            solved = tmp / f"{task.task_id}-solved"
            solved.mkdir()
            task.build(solved)
            fixture_hash = _fixture_hash(solved)
            text = task.golden(solved)
            assert task.oracle(solved, text, None), task.task_id
            for arm, base in (("native", 10_000), ("asep", 8_000)):
                records.append(
                    RunRecord(
                        task_id=task.task_id,
                        arm=arm,
                        trial=0,
                        correct=True,
                        total_tokens=base,
                        coverage_events=2,
                        missing_events=0,
                        tool_calls=1,
                        wall_s=0.01,
                        env_fingerprint="dry-run-not-measured",
                        fixture_hash=fixture_hash,
                        usage_complete=True,
                        arm_config="asep-plugin" if arm == "asep" else "baseline",
                        isolated=None,
                        oracle_intact=True,
                        optimization_evidence=(
                            (("tool_output_reduction", "verified"),) if arm == "asep" else ()
                        ),
                        synthetic=True,
                        order_index=order_index,
                    )
                )
                order_index += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _ = seed
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="validate infra; no model calls")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--model", default=os.environ.get("ASEP_EVAL_MODEL", ""))
    parser.add_argument("--out", default="")
    parser.add_argument("--tasks", default="", help="comma-separated task ids (default: all)")
    parser.add_argument(
        "--max-total-tokens", type=int, default=0, help="stop the live schedule past this spend"
    )
    parser.add_argument(
        "--max-wall-seconds", type=int, default=0, help="stop the live schedule after this time"
    )
    args = parser.parse_args(argv)

    try:
        version = subprocess.run(
            ["opencode", "--version"], capture_output=True, text=True, timeout=10, check=False
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        version = "opencode unavailable"

    if args.dry_run:
        records = _dry_run_records(seed=args.seed)
        report = build_report(
            records,
            model="dry-run-synthetic",
            mode="dry-run",
            harness_version=version,
            planned_pairs={(t.task_id, 0) for t in TASKS},
            seed=args.seed,
        )
    else:
        if os.environ.get("ASEP_LIVE_EVAL") != "1":
            print(
                "refusing live evaluation: set ASEP_LIVE_EVAL=1 (explicit authorization) "
                "and ASEP_EVAL_MODEL, or use --dry-run",
                file=sys.stderr,
            )
            return 2
        if not args.model:
            print("refusing live evaluation: --model / ASEP_EVAL_MODEL required", file=sys.stderr)
            return 2
        wanted = {t.strip() for t in args.tasks.split(",") if t.strip()}
        selected = [t for t in TASKS if not wanted or t.task_id in wanted]
        fingerprint = _env_fingerprint(args.model, version, args.seed)
        records = []
        order_index = 0
        started = time.time()
        budget_stop = ""
        for task in selected:
            if budget_stop:
                break
            for trial in range(args.trials):
                if budget_stop:
                    break
                for arm in _arm_order(args.seed, task.task_id, trial):
                    spent = sum(r.total_tokens or 0 for r in records)
                    if args.max_total_tokens and spent >= args.max_total_tokens:
                        budget_stop = f"token budget reached ({spent})"
                        break
                    if args.max_wall_seconds and time.time() - started >= args.max_wall_seconds:
                        budget_stop = "wall-time budget reached"
                        break
                    records.append(
                        run_live(
                            task,
                            arm,
                            trial,
                            args.model,
                            env_fingerprint=fingerprint,
                            order_index=order_index,
                            harness_version=version,
                        )
                    )
                    order_index += 1
        if budget_stop:
            # Missing pairs stay visible in the schedule; the report is not
            # silently completed or rerun toward a nicer interval.
            print(f"stopped early: {budget_stop}", file=sys.stderr)
        report = build_report(
            records,
            model=args.model,
            mode="live",
            harness_version=version,
            planned_pairs={
                (task.task_id, trial) for task in selected for trial in range(args.trials)
            },
            seed=args.seed,
        )

    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
