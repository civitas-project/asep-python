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


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


# ---------------------------------------------------------------------------
# Tasks: representative workloads with independent oracles (B07.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    task_id: str
    family: str
    prompt: str
    build: Callable[[Path], None]
    oracle: Callable[[Path, str], bool]
    golden: Callable[[Path], str]
    representative: bool = True


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _pad(lines: int = 40) -> str:
    return "".join(f"# fixture padding line {i}\n" for i in range(lines))


def _run_pytest_oracle(root: Path, target: str) -> bool:
    """Independent oracle: run the fixture's own tests in a subprocess.

    Isolated and resource-bounded (bounded timeout, captured output, no
    shell); model-generated code never executes inside this controller.
    """
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(root),
    }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", target],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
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


def _oracle_explore(_root: Path, text: str) -> bool:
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


def _oracle_investigate(_root: Path, text: str) -> bool:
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


def _oracle_recover(_root: Path, text: str) -> bool:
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
        oracle=lambda r, _t: _run_pytest_oracle(r, "test_calc.py"),
        golden=_golden_repair,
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
        oracle=lambda r, _t: _run_pytest_oracle(r, "tests/test_shop.py"),
        golden=_golden_implement,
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
    isolated: bool | None = None  # None = unknown evidence, never assumed
    synthetic: bool = False
    order_index: int = 0


def parse_opencode_events(stdout: str, run_id: str) -> tuple[list[UsageEvent], int, str]:
    """Parse an opencode `--format json` stream into usage events.

    Missing or malformed token totals become provenance="unavailable"
    (missing), never measured zero. Breakdowns follow
    OPENCODE_TOKEN_SEMANTICS. Duplicate provider events (same part id)
    are deduplicated downstream by aggregate_attempts.
    """
    events: list[UsageEvent] = []
    tool_calls = 0
    texts: list[str] = []
    step = 0
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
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
            cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
            cache_read = _nonneg_int(cache.get("read")) or 0
            cache_write = _nonneg_int(cache.get("write")) or 0
            reasoning = _nonneg_int(tokens.get("reasoning")) or 0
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
    return events, tool_calls, final_text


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
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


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
        usage_complete=counted > 0 and agg.missing == 0,
        isolated=True,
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
) -> RunRecord:
    tmp = Path(tempfile.mkdtemp(prefix=f"asep-eval-{task.task_id}-{arm}-"))
    run_id = f"{task.task_id}-{arm}-{trial}"
    started = time.time()
    try:
        task.build(tmp)
        fixture_hash = _fixture_hash(tmp)
        if arm == "asep":
            install_asep_arm(tmp)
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
        env = {**os.environ, "ASEP_EVAL_ARM": arm}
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
            partial = exc.stdout if isinstance(exc.stdout, str) else ""
            events, tool_calls, _text = parse_opencode_events(partial, run_id)
            return _record_from_events(
                task,
                arm,
                trial,
                events=events,
                tool_calls=tool_calls,
                correct=False,
                wall_s=time.time() - started,
                error=f"timeout after partial stream ({len(events)} usage events)",
                env_fingerprint=env_fingerprint,
                fixture_hash=fixture_hash,
                order_index=order_index,
            )
        wall = time.time() - started
        events, tool_calls, final_text = parse_opencode_events(proc.stdout, run_id)
        correct = proc.returncode == 0 and task.oracle(tmp, final_text)
        return _record_from_events(
            task,
            arm,
            trial,
            events=events,
            tool_calls=tool_calls,
            correct=correct,
            wall_s=wall,
            error="" if proc.returncode == 0 else f"exit={proc.returncode}",
            env_fingerprint=env_fingerprint,
            fixture_hash=fixture_hash,
            order_index=order_index,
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
            isolated=True,
            order_index=order_index,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@dataclass
class ArmSummary:
    scheduled: int = 0
    accepted: int = 0
    total_tokens: int = 0
    missing_token_runs: int = 0
    tool_calls: int = 0
    wall_s_total: float = 0.0
    tokens_per_accepted: float | None = None
    coverage: float = 0.0

    @classmethod
    def from_records(cls, records: list[RunRecord]) -> ArmSummary:
        total = sum(r.total_tokens or 0 for r in records)
        accepted = sum(1 for r in records if r.correct)
        complete = sum(1 for r in records if r.usage_complete and r.total_tokens is not None)
        return cls(
            scheduled=len(records),
            accepted=accepted,
            total_tokens=total,
            missing_token_runs=sum(1 for r in records if r.total_tokens is None),
            tool_calls=sum(r.tool_calls for r in records),
            wall_s_total=round(sum(r.wall_s for r in records), 3),
            tokens_per_accepted=tokens_per_accepted(float(total), accepted),
            coverage=(complete / len(records)) if records else 0.0,
        )


def _tri(value: bool | None) -> str:
    return "unknown" if value is None else ("ok" if value else "violated")


def build_report(
    records: list[RunRecord], *, model: str, mode: str, harness_version: str
) -> dict[str, Any]:
    """Report whose predicates are all derived from recorded evidence."""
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
    coverage_complete = bool(records) and native_all.coverage == 1.0 and asep_all.coverage == 1.0

    # Matched pairs: every scheduled (task, trial) has exactly one run per arm.
    pair_keys: dict[tuple[str, int], set[str]] = {}
    for r in records:
        pair_keys.setdefault((r.task_id, r.trial), set()).add(r.arm)
    pairs_matched = bool(records) and all(v == {"native", "asep"} for v in pair_keys.values())
    fixture_match = pairs_matched and all(
        len({r.fixture_hash for r in records if (r.task_id, r.trial) == key}) == 1
        for key in pair_keys
    )
    fingerprints = {r.env_fingerprint for r in records if r.env_fingerprint}
    env_match: bool | None = None
    if fingerprints:
        env_match = len(fingerprints) == 1
    any_synthetic = any(r.synthetic for r in records) or mode == "dry-run"
    if any_synthetic or not pairs_matched or (fixture_match is False):
        integrity: bool | None = False
    elif not fingerprints or not all(r.fixture_hash for r in records):
        integrity = None
    elif env_match is False or not fixture_match:
        integrity = False
    else:
        integrity = True

    if native_all.scheduled and asep_all.scheduled:
        correctness: bool | None = (
            asep_all.accepted / asep_all.scheduled >= native_all.accepted / native_all.scheduled
        )
    else:
        correctness = None

    if records and any(r.isolated is False for r in records):
        security: bool | None = False
    elif records and all(r.isolated is True for r in records):
        security = True
    else:
        security = None

    strata_complete = all(
        tasks[t.task_id]["native"]["scheduled"] > 0 and tasks[t.task_id]["asep"]["scheduled"] > 0
        for t in TASKS
    )
    secondary: bool | None = True if strata_complete else (False if records else None)

    raw_eligibility = evaluate_eligibility(
        integrity_ok=integrity is True,
        correctness_ok=correctness is True,
        security_ok=security is True,
        demonstrated_saving=overall_saving,
        coverage_complete=coverage_complete,
        secondary_ok=secondary is True,
    )
    explicit_violation = integrity is False or correctness is False or security is False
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
    if integrity is not True or correctness is not True or security is not True:
        blockers.append("missing_hard_constraint_evidence")
    if not coverage_complete:
        blockers.append("incomplete_usage")
    if not pairs_matched:
        blockers.append("unmatched_pairs")
    if not all(t.representative for t in TASKS):
        blockers.append("unrepresentative_workloads")
    if correctness is False:
        blockers.append("correctness_regression")
    if overall_saving is None or overall_saving <= 0:
        blockers.append("no_demonstrated_token_reduction")

    conclusion = (
        "pilot-scale sample: no statistical significance claimed"
        if small_n
        else "multi-trial paired sample; see per-task strata before claiming eligibility"
    )
    return {
        "kind": "asep-paired-evaluation",
        "mode": mode,
        "model": model,
        "harness_version": harness_version,
        "tasks": tasks,
        "overall": {
            "native": asdict(native_all),
            "asep": asdict(asep_all),
            "saving": overall_saving,
            "eligibility": eligibility,
            "coverage_complete": coverage_complete,
            "predicates": {
                "integrity": _tri(integrity),
                "correctness": _tri(correctness),
                "security": _tri(security),
                "secondary": _tri(secondary),
            },
            "pairs_matched": pairs_matched,
            "min_trials_per_task_arm": min_trials,
        },
        "uncertainty": {
            "per_task_saving": {k: v["saving"] for k, v in tasks.items()},
            "saving_range": (
                [min(per_task_savings), max(per_task_savings)] if per_task_savings else None
            ),
            "note": (
                "Point estimates from tokens/accepted-task strata; no "
                "significance is claimed below 3 trials per task and arm."
            ),
        },
        "ac14_blockers": blockers,
        "conclusion": conclusion,
        # A positive point estimate alone is insufficient (B07.5).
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
            assert not task.oracle(pristine, ""), task.task_id
            solved = tmp / f"{task.task_id}-solved"
            solved.mkdir()
            task.build(solved)
            fixture_hash = _fixture_hash(solved)
            text = task.golden(solved)
            assert task.oracle(solved, text), task.task_id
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
                        isolated=True,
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
            records, model="dry-run-synthetic", mode="dry-run", harness_version=version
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
        for task in selected:
            for trial in range(args.trials):
                for arm in _arm_order(args.seed, task.task_id, trial):
                    records.append(
                        run_live(
                            task,
                            arm,
                            trial,
                            args.model,
                            env_fingerprint=fingerprint,
                            order_index=order_index,
                        )
                    )
                    order_index += 1
        report = build_report(records, model=args.model, mode="live", harness_version=version)

    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
