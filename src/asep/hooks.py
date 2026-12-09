"""Version-aware harness hook adapters (ARCH §9).

Each handler maps one documented native payload to the shared Python use
cases and returns the documented native response shape. Handlers never block
or stop execution to simulate filtering:

- Claude Code `PostToolUse` supports `updatedToolOutput` replacement.
- Codex `PostToolUse` has no replacement field (`updatedMCPToolOutput` /
  `suppressOutput` are parsed but unsupported), so ASEP only observes there;
  filtering remains available through explicit MCP/CLI tools.
- Antigravity `PostToolUse` returns `{}` only, so ASEP only observes there.
  Its `SessionStart` injection surface is a system channel, so restored
  checkpoint data is never injected there either (A08).

Automatic checkpoint injection (B09): SessionStart `additionalContext` is
disabled on every harness. Textual framing alone does not establish that
the harness presents restored content without instruction authority, and
no live authority-isolation evidence exists for these surfaces; restored
checkpoints remain available through explicit CLI/MCP restore instead.

All handlers fail open to the native result on any internal problem except
authorization denial, which simply yields no ASEP action.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from asep.application import AsepService


def _text_from_response(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("output", "text", "stdout"):
            item = value.get(key)
            if isinstance(item, str):
                return item
        content = value.get("content")
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(str(part["text"]))
            return "".join(parts)
    return ""


def _service_for(payload: dict[str, Any], service: AsepService | None) -> AsepService | None:
    if service is not None:
        return service
    workspace = payload.get("cwd")
    if not isinstance(workspace, str) or not workspace:
        paths = payload.get("workspacePaths")
        if isinstance(paths, list) and paths and isinstance(paths[0], str):
            workspace = paths[0]
        else:
            return None
    root = Path(workspace)
    if not root.is_dir():
        return None
    return AsepService(root)


def handle_claude(
    event: str,
    payload: dict[str, Any],
    service: AsepService | None = None,
) -> dict[str, Any]:
    svc = _service_for(payload, service)
    if svc is None:
        return {}
    if event == "SessionStart":
        # B09: automatic checkpoint injection disabled — the authority
        # boundary of the additionalContext surface is not established
        # (framing alone is not proof). Explicit restore via CLI/MCP.
        return {}
    if event in ("PostToolUse", "PostToolUseFailure"):
        response = payload.get("tool_response")
        text = _text_from_response(response)
        if not text:
            return {}
        raw_input = payload.get("tool_input")
        tool_input: dict[str, Any] = raw_input if isinstance(raw_input, dict) else {}
        result = svc.filter_tool_output(
            {
                "tool": str(payload.get("tool_name") or "bash"),
                "command": str(tool_input.get("command") or ""),
                "output": text,
                "status": "failure" if event == "PostToolUseFailure" else "success",
                "exit_code": 1 if event == "PostToolUseFailure" else 0,
                "snapshot_original": svc.snapshot_blobs,
            }
        )
        if result["action"] != "transform":
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "updatedToolOutput": result["output"],
            }
        }
    return {}


def handle_codex(
    event: str,
    payload: dict[str, Any],
    service: AsepService | None = None,
) -> dict[str, Any]:
    svc = _service_for(payload, service)
    _ = svc
    if event == "SessionStart":
        # B09: automatic checkpoint injection disabled (see module docstring).
        return {}
    # PostToolUse / PreCompact / PostCompact / others: observe only.
    # Codex docs (checked 2026-12-08): updatedMCPToolOutput and suppressOutput
    # are parsed but not supported for PostToolUse; never block to filter.
    return {}


def handle_antigravity(
    event: str,
    payload: dict[str, Any],
    service: AsepService | None = None,
) -> dict[str, Any]:
    # A08: Antigravity SessionStart injection rides the systemMessage channel.
    # Restored checkpoint content is untrusted data and must not acquire
    # system authority (ARCH §3); no documented data-context surface exists
    # here, so automatic injection is disabled. PostToolUse is {} only.
    _ = _service_for(payload, service)
    return {}


HANDLERS = {
    "claude-code": handle_claude,
    "codex": handle_codex,
    "antigravity": handle_antigravity,
}
