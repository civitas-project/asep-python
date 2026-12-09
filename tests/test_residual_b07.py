"""B07 false-qualification regression tests for benchmarks/eval_paired.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "eval_paired_b07", REPO / "benchmarks" / "eval_paired.py"
)
assert _spec is not None and _spec.loader is not None
ev = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ev
_spec.loader.exec_module(ev)


def _step(tokens: object, *, part_id: str | None = None, session: str = "ses_x") -> str:
    part: dict[str, object] = {"tokens": tokens}
    if part_id:
        part["id"] = part_id
    return json.dumps({"type": "step_finish", "sessionID": session, "part": part})


def test_b07_missing_token_fields_are_missing_not_zero() -> None:
    stdout = "\n".join(
        [
            _step({"output": 5}, part_id="p1"),  # input missing
            _step({"input": 10}, part_id="p2"),  # output missing
            _step({}, part_id="p3"),
            _step({"input": "x", "output": 1}, part_id="p4"),  # malformed
            _step({"input": 100, "output": 10}, part_id="p5"),
        ]
    )
    events, _calls, _text = ev.parse_opencode_events(stdout, "run-1")
    agg = ev.aggregate_attempts(events)
    assert agg.counted == 1
    assert agg.missing == 4
    assert agg.total_tokens == 110


def test_b07_no_tokens_object_is_unavailable() -> None:
    stdout = _step(None, part_id="p1") + "\n" + _step("junk", part_id="p2")
    events, _c, _t = ev.parse_opencode_events(stdout, "run-1")
    agg = ev.aggregate_attempts(events)
    assert agg.counted == 0
    assert agg.missing == 2


def test_b07_cache_and_reasoning_not_double_counted() -> None:
    # Assumed opencode/AI-SDK semantics: cache.read is a subset of input and
    # reasoning a subset of output. cache.write is assumed to be part of input
    # but is not carried in UsageEvent, so it stays unverified. No subset is
    # added to the totals.
    stdout = _step(
        {
            "input": 1000,
            "output": 100,
            "reasoning": 40,
            "cache": {"read": 300, "write": 50},
        },
        part_id="p1",
    )
    events, _c, _t = ev.parse_opencode_events(stdout, "run-1")
    agg = ev.aggregate_attempts(events)
    assert agg.total_tokens == 1100
    assert agg.coverage == 1.0


def test_b07_duplicate_provider_events_deduplicated() -> None:
    line = _step({"input": 100, "output": 10}, part_id="dup")
    stdout = "\n".join([line, line, line])
    events, _c, _t = ev.parse_opencode_events(stdout, "run-1")
    agg = ev.aggregate_attempts(events)
    assert agg.counted == 1
    assert agg.total_tokens == 110
    assert agg.duplicates_removed == 2


def _record(
    task_id: str,
    arm: str,
    trial: int,
    *,
    tokens: int | None = 1000,
    correct: bool = True,
    fingerprint: str = "fp",
    fixture: str = "fx",
    **kw: object,
) -> ev.RunRecord:
    task = next((t for t in ev.TASKS if t.task_id == task_id), None)
    if arm != "asep" or task is None:
        optimization_evidence: tuple[tuple[str, str], ...] = ()
    elif task.expect_bypass:
        optimization_evidence = (("tool_output_reduction", "bypass_intentional"),)
    else:
        optimization_evidence = tuple(
            (ev._evidence_key(target), "verified") for target in task.optimization_targets
        )
    return ev.RunRecord(
        task_id=task_id,
        arm=arm,
        trial=trial,
        correct=correct,
        total_tokens=tokens,
        coverage_events=1 if tokens is not None else 0,
        missing_events=0 if tokens is not None else 1,
        tool_calls=1,
        wall_s=1.0,
        env_fingerprint=fingerprint,
        fixture_hash=fixture,
        usage_complete=tokens is not None,
        token_semantics_verified=True if tokens is not None else None,
        arm_config="asep-plugin" if arm == "asep" else "baseline",
        arm_config_verified=True,
        isolated=True,
        oracle_intact=True,
        optimization_evidence=optimization_evidence,
        **kw,  # type: ignore[arg-type]
    )


def _complete_records(trials: int, *, native_tokens: int = 1000, asep_tokens: int = 800):
    records = []
    for task in ev.TASKS:
        for trial in range(trials):
            records.append(
                _record(task.task_id, "native", trial, tokens=native_tokens, fixture=task.task_id)
            )
            records.append(
                _record(task.task_id, "asep", trial, tokens=asep_tokens, fixture=task.task_id)
            )
    return records


def test_b07_pilot_point_estimate_alone_cannot_qualify() -> None:
    report = ev.build_report(_complete_records(1), model="m", mode="live", harness_version="v")
    assert report["overall"]["saving"] > 0
    assert report["ac14"] == "EXPERIMENTAL"
    assert "pilot_scale_sample" in report["ac14_blockers"]


def test_b07_complete_multitrial_evidence_can_qualify() -> None:
    records = _complete_records(3)
    report = ev.build_report(
        records,
        model="m",
        mode="live",
        harness_version="v",
        planned_pairs={(r.task_id, r.trial) for r in records},
    )
    assert report["overall"]["predicates"] == {
        "integrity": "ok",
        "correctness": "ok",
        "per_workload_correctness": "ok",
        "security": "ok",
        "secondary": "ok",
        "optimization_exercised": "ok",
        "token_semantics": "ok",
        "configuration_equivalent": "ok",
        "uncertainty": "ok",
    }
    assert report["ac14_blockers"] == []
    assert report["ac14"] == "DEMONSTRATED"


def test_b07_env_mismatch_blocks_qualification() -> None:
    records = _complete_records(3)
    records[0].env_fingerprint = "different-env"
    report = ev.build_report(records, model="m", mode="live", harness_version="v")
    assert report["overall"]["predicates"]["integrity"] == "violated"
    assert report["ac14"] == "EXPERIMENTAL"
    assert "missing_hard_constraint_evidence" in report["ac14_blockers"]


def test_b07_unmatched_pairs_block_qualification() -> None:
    records = _complete_records(3)[:5]  # last pair incomplete
    report = ev.build_report(records, model="m", mode="live", harness_version="v")
    assert "unmatched_pairs" in report["ac14_blockers"]
    assert report["ac14"] == "EXPERIMENTAL"


def test_b07_incomplete_usage_blocks_and_is_not_zero() -> None:
    records = _complete_records(3)
    victim = next(r for r in records if r.arm == "asep")
    victim.total_tokens = None
    victim.usage_complete = False
    victim.coverage_events = 0
    victim.missing_events = 1
    report = ev.build_report(records, model="m", mode="live", harness_version="v")
    assert "incomplete_usage" in report["ac14_blockers"]
    assert report["overall"]["coverage_complete"] is False
    assert report["ac14"] == "EXPERIMENTAL"


def test_b07_correctness_regression_blocks() -> None:
    records = _complete_records(3)
    for r in records:
        if r.arm == "asep":
            r.correct = False
    report = ev.build_report(records, model="m", mode="live", harness_version="v")
    assert "correctness_regression" in report["ac14_blockers"]
    assert report["overall"]["predicates"]["correctness"] == "violated"


def test_b07_unknown_isolation_is_not_security_ok() -> None:
    records = _complete_records(3)
    for r in records:
        r.isolated = None
    report = ev.build_report(records, model="m", mode="live", harness_version="v")
    assert report["overall"]["predicates"]["security"] == "unknown"
    assert report["ac14"] == "EXPERIMENTAL"
    assert report["overall"]["eligibility"] != "eligible"


def test_b07_arm_order_seeded_and_balanced() -> None:
    orders = {ev._arm_order(7, "t", trial) for trial in range(40)}
    assert orders == {("native", "asep"), ("asep", "native")}
    assert ev._arm_order(7, "t", 3) == ev._arm_order(7, "t", 3)


def test_b07_no_inprocess_exec_of_generated_code() -> None:
    source = (REPO / "benchmarks" / "eval_paired.py").read_text()
    assert "exec(" not in source
    assert "_run_pytest_oracle" in source


def test_b07_oracles_are_independent_subprocess_checks(tmp_path: Path) -> None:
    repair = next(t for t in ev.TASKS if t.task_id == "repair-bug")
    work = tmp_path / "repair"
    work.mkdir()
    repair.build(work)
    assert repair.oracle(work, "fixed", None) is False  # buggy fixture fails its tests
    repair.golden(work)
    assert repair.oracle(work, "fixed", None) is True

    impl = next(t for t in ev.TASKS if t.task_id == "implement-multi")
    work2 = tmp_path / "impl"
    work2.mkdir()
    impl.build(work2)
    assert impl.oracle(work2, "done", None) is False
    impl.golden(work2)
    assert impl.oracle(work2, "done", None) is True


def test_b07_all_tasks_representative() -> None:
    assert all(t.representative for t in ev.TASKS)
    assert len(ev.TASKS) == 6
