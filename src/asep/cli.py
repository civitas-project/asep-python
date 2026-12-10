"""ASEP CLI: thin presentation over shared application use cases.

Machine output (`--json`) uses a stable envelope:
``{"version": 1, "status": ..., ...}``. Exit codes: 0 ok/partial,
2 stale/expired/unavailable/blocked, 3 denied/not-found/conflict,
4 internal or corrupt-store error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from asep import __version__
from asep.application import AsepError, AsepService, DeniedError
from asep.core.context import Fidelity, render_text
from asep.core.lifecycle import Checkpoint
from asep.installer import InstallConflictError
from asep.storage import CorruptStoreError

EXIT_CODES = {"ok": 0, "stale": 2, "expired": 2, "unavailable": 2, "denied": 3, "not_found": 3}


def _service(workspace: Path) -> AsepService:
    return AsepService(
        workspace.resolve(),
        snapshot_blobs=os.environ.get("ASEP_SNAPSHOT_BLOBS") == "1",
        record_decisions=os.environ.get("ASEP_EVAL_RECORD_DECISIONS") == "1",
    )


def _emit(payload: dict[str, Any], *, as_json: bool, text: str | None = None) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    elif text is not None:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
    else:
        print(json.dumps(payload, sort_keys=True))


def _add_workspace(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", default=".", help="authorized workspace root")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="asep", description="ASEP context efficiency layer")
    parser.add_argument("--version", action="version", version=f"asep {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("context", help="build a versioned context bundle")
    _add_workspace(p)
    p.add_argument("--query", default="")
    p.add_argument("--anchor", action="append", default=[])
    p.add_argument("--fidelity", default="auto", choices=[f.value for f in Fidelity])
    p.add_argument("--budget", type=int, default=None)
    p.add_argument("--high-risk", action="store_true")
    p.add_argument("--expand-hops", type=int, default=2)
    p.add_argument("--max-candidates", type=int, default=64)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("recover", help="recover exact bytes for a ref")
    _add_workspace(p)
    p.add_argument("--ref", required=True)
    p.add_argument(
        "--fidelity", default="exact", choices=["exact"], help="recovery is always exact bytes"
    )
    p.add_argument("--version", default=None)
    p.add_argument("--start", type=int, default=None)
    p.add_argument("--end", type=int, default=None)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("index", help="refresh the workspace index")
    _add_workspace(p)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("status", help="workspace/store status")
    _add_workspace(p)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("doctor", help="probe a harness runtime and capabilities")
    p.add_argument(
        "--harness", required=True, choices=["opencode", "claude-code", "codex", "antigravity"]
    )
    p.add_argument("--json", action="store_true")

    for name in ("install", "uninstall"):
        p = sub.add_parser(name, help=f"{name} ASEP integration (project scope)")
        p.add_argument(
            "--harness", required=True, choices=["opencode", "claude-code", "codex", "antigravity"]
        )
        _add_workspace(p)
        p.add_argument("--scope", default="project", choices=["project"])
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--force", action="store_true")
        p.add_argument("--json", action="store_true")

    p = sub.add_parser("purge", help="purge expired ASEP state (or all own state with --all)")
    _add_workspace(p)
    p.add_argument("--all", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("checkpoint", help="save or restore a scoped checkpoint")
    cp_sub = p.add_subparsers(dest="checkpoint_command", required=True)
    s = cp_sub.add_parser("save")
    _add_workspace(s)
    s.add_argument("--task-id", required=True)
    s.add_argument("--objective", required=True)
    s.add_argument("--constraint", action="append", default=[])
    s.add_argument("--decision", action="append", default=[])
    s.add_argument("--pending", action="append", default=[])
    s.add_argument("--failure", action="append", default=[])
    s.add_argument("--next-step", default="")
    s.add_argument("--changed-ref", action="append", default=[], help="REF=DIGEST (repeatable)")
    s.add_argument("--json", action="store_true")
    r = cp_sub.add_parser("restore")
    _add_workspace(r)
    r.add_argument("--task-id", default=None)
    r.add_argument("--json", action="store_true")

    p = sub.add_parser("handoff", help="build a scoped evidence handoff")
    _add_workspace(p)
    p.add_argument("--objective", required=True)
    p.add_argument("--recipient", default=".")
    p.add_argument("--query", default="")
    p.add_argument("--anchor", action="append", default=[])
    p.add_argument("--budget", type=int, default=None)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("mcp", help="run the MCP stdio server for a workspace")
    _add_workspace(p)

    p = sub.add_parser(
        "intercept", help="run the optional local OpenAI-compatible request interceptor"
    )
    _add_workspace(p)
    p.add_argument(
        "--upstream",
        required=True,
        help="authorized upstream chat-completions URL (the only forwarding target)",
    )
    p.add_argument("--host", default="127.0.0.1", help="local loopback bind address")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--optimize",
        action="store_true",
        help="enable the existing tool-output reduction (requires recovery in --workspace)",
    )
    p.add_argument(
        "--recovery-surface",
        choices=["mcp", "cli"],
        default=None,
        help="authorized agent recovery surface in the same workspace (required with --optimize)",
    )
    p.add_argument(
        "--record",
        default=None,
        help="append capability-aware measurement records (JSONL, no content or credentials)",
    )
    p.add_argument("--timeout", type=float, default=60.0, help="upstream timeout seconds")
    p.add_argument(
        "--stream-idle-timeout",
        type=float,
        default=None,
        help="streaming inactivity timeout seconds (default 300)",
    )
    p.add_argument("--max-request-bytes", type=int, default=None)
    p.add_argument("--max-response-bytes", type=int, default=None)

    # internal bridge transports (not public model tools)
    p = sub.add_parser("filter-output", help=argparse.SUPPRESS)
    _add_workspace(p)
    p = sub.add_parser("checkpoint-text", help=argparse.SUPPRESS)
    _add_workspace(p)
    p = sub.add_parser("hook", help=argparse.SUPPRESS)
    p.add_argument("--harness", required=True, choices=["claude-code", "codex", "antigravity"])
    p.add_argument("--event", required=True)
    _add_workspace(p)
    return parser


def _cmd_context(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    bundle = svc.build_context(
        query=args.query,
        anchors=tuple(args.anchor),
        fidelity=Fidelity(args.fidelity),
        budget_tokens=args.budget,
        high_risk=args.high_risk,
        expand_hops=args.expand_hops,
        max_candidates=args.max_candidates,
    )
    payload = {"version": 1, "status": bundle.sufficiency.value, "bundle": bundle.to_dict()}
    _emit(payload, as_json=args.json, text=render_text(bundle))
    if bundle.sufficiency.value in ("blocked", "unknown"):
        return 2
    return 0


def _cmd_recover(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    result = svc.recover(args.ref, expected_version=args.version, start=args.start, end=args.end)
    payload = {"version": 1, **result.to_dict()}
    if args.json:
        _emit(payload, as_json=True)
    elif result.status == "ok":
        if result.text is not None:
            sys.stdout.write(result.text)
        else:
            sys.stdout.write(payload["content_b64"] or "")
    else:
        print(f"recover: {result.status} ref={result.ref_id}", file=sys.stderr)
        for diag in result.diagnostics:
            print(f"  {diag}", file=sys.stderr)
    return EXIT_CODES.get(result.status, 4)


def _cmd_index(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    report = svc.index()
    payload = {
        "version": 1,
        "status": "ok",
        "generation": report.generation,
        "files": report.files,
        "parsed": report.parsed,
        "reused": report.reused,
        "removed": report.removed,
        "skipped": [{"relpath": s.relpath, "reason": s.reason} for s in report.skipped],
        "diagnostics": list(report.diagnostics),
    }
    text = (
        f"index generation={report.generation} files={report.files} "
        f"parsed={report.parsed} reused={report.reused} removed={report.removed}\n"
    )
    _emit(payload, as_json=args.json, text=text)
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    payload = {"version": 1, **svc.status()}
    text = (
        f"workspace={payload['workspace_id']} generation={payload['generation']} "
        f"sources={payload['sources']} symbols={payload['symbols']} store={payload['store']}\n"
    )
    _emit(payload, as_json=args.json, text=text)
    return 0 if payload["store"] == "ok" else 4


def _cmd_doctor(args: argparse.Namespace) -> int:
    from asep.installer import probe_harness

    info = probe_harness(args.harness)
    payload = {"version": 1, **info}
    text = (
        f"harness={info['harness']} binary={info['binary']} version={info['version']} "
        f"state={info['state']}\n"
        + "".join(
            f"  capability {c['operation']} surface={c['surface']} state={c['state']}\n"
            for c in info["capabilities"]
        )
    )
    _emit(payload, as_json=args.json, text=text)
    return 0


def _cmd_install(args: argparse.Namespace, *, uninstall: bool) -> int:
    from asep.installer import install_harness, uninstall_harness

    workspace = Path(args.workspace)
    if uninstall:
        result = uninstall_harness(workspace, args.harness, dry_run=args.dry_run)
    else:
        result = install_harness(workspace, args.harness, dry_run=args.dry_run, force=args.force)
    payload = {"version": 1, **result.to_dict()}
    text = (
        f"{result.action} harness={result.harness} dry_run={result.dry_run} "
        f"changed={result.changed} conflicts={result.conflicts}\n"
    )
    _emit(payload, as_json=args.json, text=text)
    return 3 if result.conflicts else 0


def _cmd_purge(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    if args.all:
        svc.purge_all()
        payload: dict[str, Any] = {"version": 1, "status": "ok", "purged": "all"}
        text = "purged: all ASEP state for workspace\n"
    else:
        counts = svc.purge_expired()
        payload = {"version": 1, "status": "ok", **counts}
        text = f"purged: blobs={counts['blobs']} checkpoints={counts['checkpoints']}\n"
    _emit(payload, as_json=args.json, text=text)
    return 0


def _cmd_checkpoint(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    if args.checkpoint_command == "save":
        changed: list[tuple[str, str]] = []
        for item in args.changed_ref:
            ref, _, digest = item.partition("=")
            if not ref or not digest:
                print("error: --changed-ref must be REF=DIGEST", file=sys.stderr)
                return 4
            changed.append((ref, digest))
        cp = Checkpoint(
            task_id=args.task_id,
            seq=0,
            objective=args.objective,
            constraints=tuple(args.constraint),
            decisions=tuple(args.decision),
            changed_refs=tuple(changed),
            pending=tuple(args.pending),
            failures=tuple(args.failure),
            next_step=args.next_step,
            created_at=time.time(),
        )
        seq = svc.save_checkpoint(cp)
        payload = {"version": 1, "status": "ok", "seq": seq, "task_id": args.task_id}
        _emit(payload, as_json=args.json, text=f"checkpoint saved seq={seq}\n")
        return 0
    restored = svc.restore_checkpoint(args.task_id)
    if restored is None:
        print("checkpoint: unavailable", file=sys.stderr)
        return 2
    payload = {
        "version": 1,
        "status": "ok",
        "seq": restored.seq,
        "task_id": restored.task_id,
        "objective": restored.objective,
        "stale_refs": svc.checkpoint_freshness(restored),
    }
    _emit(payload, as_json=args.json, text=(svc.checkpoint_text() or "") + "\n")
    return 0


def _cmd_handoff(args: argparse.Namespace) -> int:
    svc = _service(Path(args.workspace))
    result = svc.build_handoff(
        objective=args.objective,
        recipient_root=(Path(args.workspace) / args.recipient)
        if not Path(args.recipient).is_absolute()
        else Path(args.recipient),
        query=args.query,
        anchors=tuple(args.anchor),
        budget_tokens=args.budget,
    )
    payload = {"version": 1, **result}
    _emit(payload, as_json=args.json, text=result["text"])
    return 0


def _read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _cmd_filter_output(args: argparse.Namespace) -> int:
    payload = _read_stdin_json()
    workspace = str(payload.get("workspace") or args.workspace)
    try:
        svc = _service(Path(workspace))
        result = svc.filter_tool_output(payload)
    except Exception:  # noqa: BLE001 - bridge must safe-fallback to native output
        result = {"action": "pass", "output": str(payload.get("output") or "")}
    print(json.dumps(result, sort_keys=True))
    return 0


def _cmd_checkpoint_text(args: argparse.Namespace) -> int:
    payload = _read_stdin_json()
    workspace = str(payload.get("workspace") or args.workspace)
    text: str | None = None
    try:
        text = _service(Path(workspace)).checkpoint_text()
    except Exception:  # noqa: BLE001 - additive context only; failure adds nothing
        text = None
    print(json.dumps({"text": text}, sort_keys=True))
    return 0


def _cmd_hook(args: argparse.Namespace) -> int:
    from asep.hooks import HANDLERS

    payload = _read_stdin_json()
    result: dict[str, Any] = {}
    try:
        handler = HANDLERS[args.harness]
        svc = (
            _service(Path(payload.get("cwd") or args.workspace))
            if isinstance(payload.get("cwd"), str)
            else None
        )
        result = handler(args.event, payload, svc)
    except Exception:  # noqa: BLE001 - hooks never break native execution
        result = {}
    print(json.dumps(result, sort_keys=True))
    return 0


def _cmd_intercept(args: argparse.Namespace) -> int:
    from asep.interceptor import InterceptorConfig, run_interceptor

    options: dict[str, Any] = {}
    if args.recovery_surface is not None:
        options["recovery_surface"] = args.recovery_surface
    if args.stream_idle_timeout is not None:
        options["stream_idle_timeout_seconds"] = args.stream_idle_timeout
    if args.max_request_bytes is not None:
        options["max_request_bytes"] = args.max_request_bytes
    if args.max_response_bytes is not None:
        options["max_response_bytes"] = args.max_response_bytes
    try:
        config = InterceptorConfig(
            upstream_url=args.upstream,
            host=args.host,
            port=args.port,
            workspace=Path(args.workspace),
            optimize=args.optimize,
            record_path=Path(args.record) if args.record else None,
            timeout_seconds=args.timeout,
            **options,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    run_interceptor(config)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "context":
            return _cmd_context(args)
        if args.command == "recover":
            return _cmd_recover(args)
        if args.command == "index":
            return _cmd_index(args)
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "doctor":
            return _cmd_doctor(args)
        if args.command == "install":
            return _cmd_install(args, uninstall=False)
        if args.command == "uninstall":
            return _cmd_install(args, uninstall=True)
        if args.command == "purge":
            return _cmd_purge(args)
        if args.command == "checkpoint":
            return _cmd_checkpoint(args)
        if args.command == "handoff":
            return _cmd_handoff(args)
        if args.command == "mcp":
            from asep.mcp_server import run_server

            run_server(Path(args.workspace))
            return 0
        if args.command == "intercept":
            return _cmd_intercept(args)
        if args.command == "filter-output":
            return _cmd_filter_output(args)
        if args.command == "checkpoint-text":
            return _cmd_checkpoint_text(args)
        if args.command == "hook":
            return _cmd_hook(args)
    except CorruptStoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except InstallConflictError as exc:
        print(f"conflict: {exc}", file=sys.stderr)
        return 3
    except DeniedError as exc:
        print(f"denied: {exc}", file=sys.stderr)
        return 3
    except AsepError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
