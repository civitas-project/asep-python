"""Paired native vs native+ASEP live evaluation (ARCH §11, directive Phase 5).

Live runs happen ONLY with explicit authorization: set ASEP_LIVE_EVAL=1 and
ASEP_EVAL_MODEL=<provider/model>. Without that guard the runner refuses to
call any model. `--dry-run` builds every fixture, validates oracles against
synthetic artifacts, and exercises aggregation without model calls.

Metric: T_v = total attributable tokens (all scheduled runs incl. failures)
divided by accepted completed tasks (core.evaluation). A single pair proves
nothing; the report says so. ASEP optimizations stay experimental/off unless
this procedure demonstrates a saving under complete coverage.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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


@dataclass(frozen=True)
class Task:
    task_id: str
    family: str
    prompt: str
    build: Callable[[Path], None]
    oracle: Callable[[Path, str], bool]


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _pytest_fixture(root: Path) -> None:
    pad = "\n".join(f"def test_pad_{i:02d}():\n    assert True\n" for i in range(40))
    _write(root, "test_alloc.py", pad + "\ndef test_alloc():\n    assert 112 == 128\n")


def _oracle_pytest_failure(_root: Path, text: str) -> bool:
    return "test_alloc" in text and "112" in text


TASKS: tuple[Task, ...] = (
    Task(
        task_id="explore-grep",
        family="repository_exploration",
        prompt=(
            "Use your bash tool to run exactly: grep -rn unique_token_z . "
            "Then reply with the exact first line of the tool output, and nothing else."
        ),
        build=lambda r: (
            _write(r, "src/alpha.py", "VALUE = 'unique_token_z'\n"),
            _write(r, "src/beta.py", "OTHER = 1\n"),
        ),
        oracle=lambda _r, t: "src/alpha.py" in t,
    ),
    Task(
        task_id="diagnose-pytest",
        family="bug_diagnosis_and_repair",
        prompt=(
            "Use your bash tool to run exactly: python3 -m pytest -q test_alloc.py . "
            "Then reply with the FAILED test id and its assertion line, and nothing else."
        ),
        build=_pytest_fixture,
        oracle=_oracle_pytest_failure,
    ),
    Task(
        task_id="implement-solve",
        family="multi_file_implementation",
        prompt=(
            "Use your bash tool to create a file solution.py containing exactly "
            "the function: def solve(x): return x * 2 + 1 . "
            "Then reply with the word done."
        ),
        build=lambda r: _write(r, "notes.txt", "implement solve per instructions\n"),
        oracle=lambda r, _t: _impl_oracle(r),
    ),
    Task(
        task_id="investigate-failure",
        family="test_failure_investigation",
        prompt=(
            "Use your bash tool to run exactly: python3 -m pytest -v test_alloc.py . "
            "Then reply with the exact first line of the tool output, and nothing else."
        ),
        build=_pytest_fixture,
        oracle=lambda _r, t: "test session starts" in t or "asep-filtered" in t,
    ),
    Task(
        task_id="recover-evidence",
        family="long_running_context_recovery",
        prompt=(
            "Use your bash tool to run exactly: python3 -m pytest -v test_alloc.py . "
            "Then reply with the FAILED test id and the exact E assertion line "
            "from the output, and nothing else."
        ),
        build=_pytest_fixture,
        oracle=_oracle_pytest_failure,
    ),
)


def _impl_oracle(root: Path) -> bool:
    sol = root / "solution.py"
    if not sol.is_file():
        return False
    try:
        ns: dict[str, Any] = {}
        exec(sol.read_text(encoding="utf-8"), ns)
        return ns["solve"](21) == 43
    except Exception:
        return False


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


def parse_opencode_events(stdout: str, run_id: str) -> tuple[list[UsageEvent], int, str]:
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
        if obj.get("type") == "tool_use":
            tool_calls += 1
        elif obj.get("type") == "text":
            texts.append(str(part.get("text") or ""))
        elif obj.get("type") == "step_finish":
            tokens = part.get("tokens") or {}
            cache = tokens.get("cache") or {}
            events.append(
                UsageEvent(
                    provider="opencode",
                    request_id=f"{obj.get('sessionID', 'ses')}-{step}",
                    attempt_id=run_id,
                    input_tokens=int(tokens.get("input") or 0),
                    output_tokens=int(tokens.get("output") or 0),
                    cached_input_tokens=int(cache.get("read") or 0),
                    reasoning_tokens=int(tokens.get("reasoning") or 0),
                    cached_subset_of_input=False,
                    reasoning_subset_of_output=False,
                    provenance="measured",
                )
            )
            step += 1
    final_text = texts[-1] if texts else ""
    return events, tool_calls, final_text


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


def run_live(task: Task, arm: str, trial: int, model: str) -> RunRecord:
    tmp = Path(tempfile.mkdtemp(prefix=f"asep-eval-{task.task_id}-{arm}-"))
    run_id = f"{task.task_id}-{arm}-{trial}"
    started = time.time()
    try:
        task.build(tmp)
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
        proc = subprocess.run(
            cmd, cwd=tmp, capture_output=True, text=True, timeout=TIMEOUT_S, check=False
        )
        wall = time.time() - started
        events, tool_calls, final_text = parse_opencode_events(proc.stdout, run_id)
        agg = aggregate_attempts(events)
        correct = proc.returncode == 0 and task.oracle(tmp, final_text)
        return RunRecord(
            task_id=task.task_id,
            arm=arm,
            trial=trial,
            correct=correct,
            total_tokens=agg.total_tokens if agg.counted else None,
            coverage_events=agg.counted,
            missing_events=agg.missing,
            tool_calls=tool_calls,
            wall_s=round(wall, 3),
            error="" if proc.returncode == 0 else f"exit={proc.returncode}",
        )
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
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
        counted = sum(r.coverage_events for r in records)
        missing = sum(r.missing_events for r in records)
        return cls(
            scheduled=len(records),
            accepted=accepted,
            total_tokens=total,
            missing_token_runs=sum(1 for r in records if r.total_tokens is None),
            tool_calls=sum(r.tool_calls for r in records),
            wall_s_total=round(sum(r.wall_s for r in records), 3),
            tokens_per_accepted=tokens_per_accepted(float(total), accepted),
            coverage=(counted / (counted + missing)) if (counted + missing) else 0.0,
        )


def build_report(
    records: list[RunRecord], *, model: str, mode: str, harness_version: str
) -> dict[str, Any]:
    tasks: dict[str, Any] = {}
    for task in TASKS:
        native = ArmSummary.from_records(
            [r for r in records if r.task_id == task.task_id and r.arm == "native"]
        )
        asep = ArmSummary.from_records(
            [r for r in records if r.task_id == task.task_id and r.arm == "asep"]
        )
        task_saving = saving(native.tokens_per_accepted, asep.tokens_per_accepted)
        tasks[task.task_id] = {
            "family": task.family,
            "native": asdict(native),
            "asep": asdict(asep),
            "saving": task_saving,
        }
    native_all = ArmSummary.from_records([r for r in records if r.arm == "native"])
    asep_all = ArmSummary.from_records([r for r in records if r.arm == "asep"])
    overall_saving = saving(native_all.tokens_per_accepted, asep_all.tokens_per_accepted)
    coverage_complete = native_all.coverage == 1.0 and asep_all.coverage == 1.0
    correctness_ok = (
        native_all.accepted > 0
        and asep_all.accepted > 0
        and asep_all.accepted / max(asep_all.scheduled, 1)
        >= native_all.accepted / max(native_all.scheduled, 1)
    )
    eligibility = evaluate_eligibility(
        integrity_ok=True,
        correctness_ok=correctness_ok,
        security_ok=True,
        demonstrated_saving=overall_saving,
        coverage_complete=coverage_complete,
        secondary_ok=True,
    )
    per_task_trials = [
        len([r for r in records if r.task_id == t.task_id and r.arm == arm])
        for t in TASKS
        for arm in ("native", "asep")
    ]
    small_n = (min(per_task_trials) if per_task_trials else 0) < 3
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
        },
        "conclusion": conclusion,
        # Synthetic dry-run numbers can never demonstrate savings.
        "ac14": (
            "EXPERIMENTAL" if mode == "dry-run" or eligibility != "eligible" else "DEMONSTRATED"
        ),
    }


def _dry_run_records() -> list[RunRecord]:
    """Validate fixtures/oracles/aggregation without any model call."""
    records: list[RunRecord] = []
    tmp = Path(tempfile.mkdtemp(prefix="asep-eval-dry-"))
    try:
        for task in TASKS:
            work = tmp / task.task_id
            work.mkdir()
            task.build(work)
            # Synthetic perfect answers prove each oracle accepts correct work
            # and rejects empty work; usage numbers are fabricated for
            # aggregation plumbing only and labeled mode=dry-run.
            if task.task_id == "implement-solve":
                _write(work, "solution.py", "def solve(x):\n    return x * 2 + 1\n")
                assert task.oracle(work, "done")
                empty = work / "empty"
                empty.mkdir()
                assert not task.oracle(empty, "done")
            else:
                good = {
                    "explore-grep": "src/alpha.py:1:VALUE = 'unique_token_z'",
                    "diagnose-pytest": "FAILED test_alloc.py::test_alloc 112",
                    "investigate-failure": (
                        "============================= test session starts "
                        "=============================="
                    ),
                    "recover-evidence": "FAILED test_alloc.py::test_alloc 112",
                }[task.task_id]
                assert task.oracle(work, good)
                assert not task.oracle(work, "unrelated answer")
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
                    )
                )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="validate infra; no model calls")
    parser.add_argument("--trials", type=int, default=1)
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
        records = _dry_run_records()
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
        records = []
        for task in selected:
            for trial in range(args.trials):
                for arm in ("native", "asep"):
                    records.append(run_live(task, arm, trial, args.model))
        report = build_report(records, model=args.model, mode="live", harness_version=version)

    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
