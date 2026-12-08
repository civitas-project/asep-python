# ASEP capability matrix

Evidence states are capability-specific (never blanket tiers). `fixture` =
tested in this repo against documented payload shapes; `live load` = the
installed runtime loaded the integration without a model call; `live` =
exercised end-to-end in the runtime. Re-probe after harness version changes.

Last probed: 2026-12-08.

## OpenCode (reference integration)

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| `opencode --version` → 2.4.5 (local probe) | CLI (`asep doctor`, install) | live (probe) | `tests/test_cli.py::test_doctor_opencode_shape` |
| MCP stdio, SDK `mcp==2.3.0` | `context`, `recover` tools | fixture-verified | `tests/test_mcp.py` (real SDK client: initialize/list/call) |
| V2 `ctx.tool.hook("execute.after")` | tool-result replacement (bridge) | fixture-verified; enabled only with plugin option `enabled: true` | `tests/test_opencode_bridge.py` (bun harness: transform, timeout fallback, disabled registers nothing) |
| V2 plugin load in OpenCode 2.4.5 | bridge `setup(ctx)` | live load (no model call) | isolated `opencode --standalone debug agents` in a temp workspace (isolated HOME): log `loading plugin id=.../.opencode/plugins/asep entrypoint=.../index.ts`, no error, default and `enabled: true` config |
| V2 `ctx.session.hook("context")` | checkpoint context addition | fixture-verified; live transform unverified | bridge fixture; no model call authorized |
| V1 `tool.execute.after` | tool-result replacement (bridge `server()`) | documented; code shipped, untested live (no V1 runtime here) | `bridges/opencode/index.ts` |

Notes: automatic transformation is off unless the plugin option
`enabled` is exactly `true` and (for replacement) `snapshotOriginal` is
authorized, so the original remains recoverable. Duplicate registration
(auto-discovered + configured) is harmless: the Python filter is idempotent.

## Claude Code

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| binary absent in this environment (`claude` not found) | CLI / MCP baseline | documented; live BLOCKED | generic CLI/MCP tests |
| Hooks docs checked 2026-12-08 | `PostToolUse` → `hookSpecificOutput.updatedToolOutput` | fixture-verified | `tests/test_hooks.py::test_claude_post_tool_use_replaces_with_updated_tool_output` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `additionalContext` | fixture-verified | `tests/test_hooks.py::test_claude_session_start_adds_checkpoint` |

Next probe: install Claude Code, project-scope `asep install --harness
claude-code`, run a scoped `pytest` tool call, compare native vs replaced
output, then `asep uninstall --harness claude-code`.

## Codex

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| `codex --version` → codex-cli 0.166.0 (local probe) | CLI / MCP baseline | documented; live model run not authorized | `tests/test_installer.py::test_doctor_probe_shape_for_all_harnesses` |
| Hooks docs checked 2026-12-08 | `PostToolUse` replacement | **unsupported** (`updatedMCPToolOutput`/`suppressOutput` parsed but not supported) — ASEP observes only, never blocks to filter | `tests/test_hooks.py::test_codex_post_tool_use_observe_only_never_replace_or_block` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `additionalContext` | fixture-verified | `tests/test_hooks.py::test_codex_session_start_additional_context` |

Explicit MCP/CLI tools are the supported filtering path for Codex.

## Antigravity

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| binary absent in this environment | CLI / MCP baseline | documented; live BLOCKED | generic CLI/MCP tests |
| Hooks docs checked 2026-12-08 | `PostToolUse` output `{}` only | replacement **unsupported** — ASEP observes only | `tests/test_hooks.py::test_antigravity_session_start_inject_and_post_observe` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `injectSteps` | fixture-verified | same test |

Config location (workspace): `.agents/hooks.json`.
