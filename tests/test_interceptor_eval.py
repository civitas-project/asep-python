"""Interceptor-specific matched evaluation: configuration, attribution, stops."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "benchmarks" / "interceptor-pilot.toml"

_spec = importlib.util.spec_from_file_location(
    "eval_paired_interceptor", REPO / "benchmarks" / "eval_paired.py"
)
assert _spec is not None and _spec.loader is not None
ev = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ev
_spec.loader.exec_module(ev)


def _interceptor_record(**overrides: object) -> str:
    record: dict[str, object] = {
        "request_id": "asep-1",
        "optimized_messages": 0,
        "bypassed_messages": 0,
        "provider_usage": None,
        "status_code": 200,
        "optimization_ms": None,
        "stream_outcome": "complete",
        "error": None,
    }
    record.update(overrides)
    return json.dumps(record)


def test_interceptor_pilot_is_matched_and_not_authorized() -> None:
    pilot = ev.load_pilot_config(CONFIG)
    assert pilot.interceptor is not None
    plan = pilot.interceptor
    assert plan.arm_configs == ("interceptor-observe", "interceptor-optimize")
    assert pilot.model == f"{plan.provider_id}/{plan.model_id}"
    assert pilot.model == "opencode/subq-savant-1.4-free"
    assert plan.recovery_surface == "mcp"
    assert pilot.planned_pairs() == [
        (task, trial) for task in pilot.tasks for trial in range(pilot.trials)
    ]
    assert pilot.planned_runs() == 18


def test_interceptor_dry_run_keeps_arm_configuration_equivalent() -> None:
    pilot = ev.load_pilot_config(CONFIG)
    selected = [t for t in ev.TASKS if t.task_id in set(pilot.tasks)]
    records = ev._dry_run_records(
        seed=pilot.seed,
        tasks=selected,
        trials=pilot.trials,
        arm_configs=ev._expected_arm_configs(pilot),
    )
    report = ev.build_report(
        records,
        model="dry-run-synthetic",
        mode="dry-run",
        harness_version="v2.5.1",
        planned_pairs={(r.task_id, r.trial) for r in records},
        seed=pilot.seed,
        pilot=pilot,
    )
    assert report["overall"]["predicates"]["configuration_equivalent"] == "ok"
    assert report["interceptor_experiment"]["baseline"] == "interceptor-observe"
    assert report["interceptor_experiment"]["treatment"] == "interceptor-optimize"
    assert report["interceptor_experiment"]["independent_tool_plugin"] is False
    assert report["ac14"] == "EXPERIMENTAL"


def test_interceptor_records_attribute_requests_and_preserve_gaps(tmp_path: Path) -> None:
    path = tmp_path / "intercept.jsonl"
    path.write_text(
        "\n".join(
            [
                _interceptor_record(
                    request_id="r1",
                    optimized_messages=2,
                    provider_usage={"single_count_total": 100},
                    optimization_ms=5,
                ),
                _interceptor_record(
                    request_id="r2",
                    optimization_ms=0,
                    stream_outcome="incomplete",
                    error="incomplete_stream",
                ),
                _interceptor_record(
                    request_id="r3",
                    status_code=None,
                    optimization_ms=None,
                    stream_outcome=None,
                    error="ConnectError",
                ),
                "{malformed",
            ]
        )
        + "\n"
    )
    measurement = ev._read_interceptor_records(path)
    assert measurement.requests == 3
    assert measurement.optimized_messages == 2
    assert measurement.provider_totals == (100,)
    assert measurement.provider_total == 100
    assert measurement.provider_missing == 2
    assert measurement.failed_requests == 2
    assert measurement.optimization_ms == 5
    assert measurement.optimization_active_records == 2
    assert measurement.optimization_inactive_records == 1
    assert measurement.request_ids == ("r1", "r2", "r3")
    assert measurement.stream_outcomes == {"complete": 1, "incomplete": 1}
    assert measurement.malformed_records == 1
    assert measurement.record_sha256

    record = ev.RunRecord(
        task_id="investigate-failure",
        arm="asep",
        trial=0,
        correct=True,
        total_tokens=57,
        coverage_events=1,
        missing_events=0,
        tool_calls=1,
        wall_s=0.1,
    )
    ev._attach_interceptor(record, measurement)
    assert record.interceptor_provider_total == 100
    assert record.interceptor_provider_missing == 2
    assert record.interceptor_failed_requests == 2
    assert record.interceptor_optimization_ms == 5
    assert record.interceptor_request_ids == ("r1", "r2", "r3")


def test_interceptor_arm_configuration_is_observed_not_labelled(tmp_path: Path) -> None:
    plan = ev.InterceptorPlan(
        upstream_url="https://upstream.test/v1/chat/completions",
        provider_id="opencode",
        model_id="subq-savant-1.4-free",
    )
    ev._write_interceptor_config(tmp_path, plan, 8765)
    record_path = tmp_path / ".asep" / "intercept.jsonl"
    record_path.parent.mkdir()

    record_path.write_text(_interceptor_record(optimization_ms=None) + "\n")
    assert ev._interceptor_arm_configuration(tmp_path, "native", plan, record_path) == (
        "interceptor-observe",
        True,
    )

    record_path.write_text(_interceptor_record(optimization_ms=0) + "\n")
    assert ev._interceptor_arm_configuration(tmp_path, "asep", plan, record_path) == (
        "interceptor-optimize",
        True,
    )
    # An observation-only arm that actually optimized is a mismatch.
    assert ev._interceptor_arm_configuration(tmp_path, "native", plan, record_path) == (
        "interceptor-observe",
        False,
    )

    record_path.unlink()
    assert ev._interceptor_arm_configuration(tmp_path, "asep", plan, record_path) == (
        "interceptor-optimize",
        None,
    )


def test_interceptor_stop_conditions_are_enforced() -> None:
    pilot = ev.load_pilot_config(CONFIG)
    assert (
        ev._budget_stop_reason([], pilot, elapsed_s=0, scheduled=pilot.max_trials)
        == f"trial budget reached ({pilot.max_trials})"
    )
    incomplete = ev.RunRecord(
        task_id="investigate-failure",
        arm="asep",
        trial=0,
        correct=False,
        total_tokens=None,
        coverage_events=0,
        missing_events=1,
        tool_calls=0,
        wall_s=0.1,
        usage_complete=False,
    )
    assert ev._rule_stop_reason([incomplete], pilot) == "accounting unavailable"


def test_token_semantics_registry_is_version_specific() -> None:
    assert ev.token_semantics_doc("opencode v2.4.5") is not None
    assert ev.token_semantics_doc("opencode v2.5.1") is not None
    assert ev.token_semantics_doc("opencode v9.9.9") is None
    assert ev.token_semantics_doc("") is None
