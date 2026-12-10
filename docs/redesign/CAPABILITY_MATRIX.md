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
| V2 `ctx.tool.hook("execute.after")` | tool-result replacement (bridge) | **live verified (scoped)**: shell/bash tool results in pytest format, with `enabled` + `snapshotOriginal`; disabled otherwise | `tests/test_opencode_bridge.py` (bun fixture) + 2026-12-08 live runs below |
| V2 plugin load in OpenCode 2.4.5 | bridge `setup(ctx)` | live load (no model call) | isolated `opencode --standalone debug agents` in a temp workspace (isolated HOME): log `loading plugin id=.../.opencode/plugins/asep entrypoint=.../index.ts`, no error, default and `enabled: true` config |
| V2 `ctx.session.hook("context")` | checkpoint context addition | **disabled (A08)**: surface writes only the system channel (`event.system`); restored data must not acquire system authority (ARCH §3) | `tests/test_stabilization.py::test_a08_*`; bridge registers no session hook |
| V1 `tool.execute.after` | tool-result replacement (bridge `server()`) | documented; code shipped, untested live (no V1 runtime here) | `bridges/opencode/index.ts` |

Notes: automatic transformation is off unless the plugin option
`enabled` is exactly `true` and (for replacement) `snapshotOriginal` is
authorized, so the original remains recoverable. Duplicate registration
(auto-discovered + configured) is harmless: the Python filter is idempotent.

Live evidence (2026-12-08, isolated temp workspace, `opencode --standalone
run --archived --auto -m opencode/tinsel-alpha-free`): the model executed
`pytest -v` (5,755-byte output, 1 failed/60 passed); the tool result it
received began `asep-filtered: tool=shell format=pytest … omitted_lines=78`
with all failure evidence retained, and the model quoted that line verbatim.
The original was snapshot-retained and `asep recover blob:…` returned the
exact original bytes. A matched n=1 pilot pair (native 11,789 vs +ASEP
11,896 provider-reported tokens) showed no demonstrable reduction —
inconclusive, see `benchmarks/pilot-live-n1.json`; this verifies transform
correctness, not token savings (AC-14 stays experimental/off).

## Claude Code

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| binary absent in this environment (`claude` not found) | CLI / MCP baseline | documented; live BLOCKED | generic CLI/MCP tests |
| Hooks docs checked 2026-12-08 | `PostToolUse` → `hookSpecificOutput.updatedToolOutput` | fixture-verified | `tests/test_hooks.py::test_claude_post_tool_use_replaces_with_updated_tool_output` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `additionalContext` | **disabled (B09)**: authority boundary not established; framing alone is not proof of isolation | `tests/test_residual_b09.py::test_b09_claude_and_codex_sessionstart_injection_disabled` |

Next probe: install Claude Code, project-scope `asep install --harness
claude-code`, run a scoped `pytest` tool call, compare native vs replaced
output, then `asep uninstall --harness claude-code`.

## Codex

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| `codex --version` → codex-cli 0.166.0 (local probe) | CLI / MCP baseline | documented; live model run not authorized | `tests/test_installer.py::test_doctor_probe_shape_for_all_harnesses` |
| Hooks docs checked 2026-12-08 | `PostToolUse` replacement | **unsupported** (`updatedMCPToolOutput`/`suppressOutput` parsed but not supported) — ASEP observes only, never blocks to filter | `tests/test_hooks.py::test_codex_post_tool_use_observe_only_never_replace_or_block` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `additionalContext` | **disabled (B09)**: same authority-boundary reasoning as Claude | `tests/test_residual_b09.py::test_b09_claude_and_codex_sessionstart_injection_disabled` |

Explicit MCP/CLI tools are the supported filtering path for Codex.

## Antigravity

| Version evidence | Surface / operation | State | Evidence |
|---|---|---|---|
| `agy --version` → 1.5.26 (`~/.local/bin/agy`, doctor probe live) | CLI / MCP baseline | version live; hook execution BLOCKED (needs an authorized agy model session) | `asep doctor --harness antigravity` |
| Hooks docs checked 2026-12-08 | `PostToolUse` output `{}` only | replacement **unsupported** — ASEP observes only | `tests/test_hooks.py::test_antigravity_observe_only_no_system_injection` |
| Hooks docs checked 2026-12-08 | `SessionStart` → `injectSteps` (systemMessage) | **unsupported (A08)**: only documented surface is a system channel; automatic injection disabled | `tests/test_stabilization.py::test_a08_antigravity_no_system_channel_injection` |

Config location (workspace): `.agents/hooks.json`.

## Request interception surface (OpenAI-compatible Chat Completions)

Optional local boundary: `asep intercept --upstream URL` runs in the
foreground and binds loopback only (`127.0.0.1` by default; `::1`/`localhost`
allowed). Non-loopback binds are rejected. A harness must support pointing
its base URL at the local server; ASEP never edits global harness
configuration. Only `/v1/chat/completions` and `/chat/completions` are served;
other paths are rejected and never forwarded. The interceptor follows no
redirects, ignores proxy environment variables and forwards only to the one
configured upstream.

| Capability | State | Evidence |
|---|---|---|
| Non-streaming relay (status, end-to-end headers with multiplicity, body) | fixture-verified | `tests/test_interceptor.py`; installed-wheel loopback smoke |
| Streaming SSE relay (bytes unchanged) | fixture-verified and real-TCP verified | `tests/test_interceptor.py`, `tests/test_interceptor_http.py` |
| Stream outcome classification (complete / incomplete / upstream error / cancelled / disconnected) | verified with a real local HTTP client: an interrupted or clean-but-unterminated stream is never presented downstream as completion | `tests/test_interceptor_http.py` |
| Provider usage observation (JSON and SSE) | fixture-verified; only named numeric components, missing stays unavailable | `tests/test_interceptor.py` |
| Provider usage integrity (negative/malformed rejected, contradictions detected) | fixture-verified | `tests/test_core_interception.py` |
| Provider usage semantics | **UNKNOWN by default**; inclusive/exclusive component normalization only with version-specific evidence. An explicit provider total is preserved as `provider_supplied`, never replaced by a derived total | `tests/test_core_interception.py`, `tests/test_interceptor.py` |
| Upstream error/429 relay, no implicit retry | fixture-verified | `tests/test_interceptor.py` |
| Client-disconnect cancellation and upstream cleanup | fixture-verified; real-TCP test observes the upstream connection close | `tests/test_interceptor.py`, `tests/test_interceptor_http.py` |
| Credential non-retention | fixture-verified (measurement records contain no header values) | `tests/test_interceptor.py` |
| Agent-accessible recovery before transformation | verified through the actual interfaces: CLI subprocess with workspace-identity check, MCP stdio server, post-transform exact-recovery check; unknown capability preserves the original | `tests/test_interceptor.py` |
| Tool-output optimization + exact recovery | fixture-verified; opt-in `--optimize` with an authorized workspace | `tests/test_interceptor.py` |
| Double-transformation prevention | fixture-verified (shared idempotence marker) | `tests/test_interceptor.py` |
| Interception latency buckets (classification, optimization, upstream, streaming, total) | fixture-verified with deterministic local delays | `tests/test_interceptor.py` |
| Bounded request/response observation | fixture-verified and real-TCP verified (request cap, every buffered response path including streaming error envelopes, SSE line cap) | `tests/test_interceptor.py`, `tests/test_interceptor_http.py` |
| Harness endpoint compatibility | **verified with installed OpenCode 2.5.1** against a deterministic synthetic upstream using project-scoped config; no live provider request | Harness integration, `IMPLEMENTATION_STATUS.md` |

Harness interoperability is established with the installed OpenCode binary and
a synthetic upstream. Live provider use remains `UNKNOWN`: no live model
request was made. Provider-reported usage observed at this boundary is not
verified complete task-level consumption.

Supported configuration: loopback bind, one fixed upstream URL, one
OpenAI-compatible Chat Completions path set, optional workspace-bound
optimization with an explicitly declared `mcp` or `cli` recovery surface.
Unsupported and rejected: non-loopback binds, upstream URLs with embedded
credentials/query/fragment, optimization without a workspace or recovery
surface, unsupported recovery surfaces, multiple upstreams and other API
protocols.

Known limitations: only the OpenAI-compatible Chat Completions paths are
served; the harness must support a custom base URL; the harness's actual
access to the declared recovery surface is an operator assertion (only the
ASEP workspace side is probed); HTTP clients are per-request (no cross-request
connection reuse is claimed); byte counts describe the observed HTTP payload
(after transport decoding), not wire bytes; a streaming response is bounded
incrementally rather than buffered. Requests and measurement records never
contain credentials or prompt/tool text.

## Evaluation evidence (AC-14)

| Evidence | State | Notes |
|---|---|---|
| Oracle independence from the model's writable scope | fixture-verified | `tests/test_residual_c05_c06.py`: authoritative fixture snapshot outside the task dir; unexpected fixture modification is an integrity failure |
| Execution isolation | **VALIDATED (bubblewrap)** | Offline probes through the same invocation as live runs validate: host home and host `/tmp` hidden (oracle fixtures live outside the sandbox), host mounts read-only, workspace writable, env allowlisted, pid namespace isolated, pinned harness executes (`tests/test_sandbox_isolation.py`). Network egress remains **shared**: bubblewrap alone cannot filter it and no egress proxy is approved |
| Live execution gate | **enforced** | Reporting and execution share one readiness policy; an unvalidated environment, a failed offline validation or missing operator authorization refuses execution before the model runner is invoked (`tests/test_residual_e01_e04.py` F01) |
| Provider token semantics | normalized at adapter | OpenCode v2.4.5 reports exclusive components: prompt = input + cache.read + cache.write, completion = output + reasoning. `cache.write` is carried as `other_tokens`; contradictions abort, unexercised components stay UNKNOWN, context-sized prompt tokens remain UNKNOWN |
| Empirical token savings | **EXPERIMENTAL** | No authorized live multi-trial evaluation; isolation is validated but authorization is missing; AC-14 cannot qualify |

## Qualification-readiness evidence (D01–D05)

| Evidence | State | Notes |
|---|---|---|
| Generation-consistent retrieval | established | Snapshot, FTS coverage validation and MATCH share one read transaction; a mismatch uses exhaustive authorized retrieval instead of silently omitting candidates |
| Recoverable blob reclamation | established | Durable pending queue + bounded reconciliation; interruption/restart, repeated purge and concurrent retain are tested |
| Uncertainty estimates the primary objective | established | Stratified paired bootstrap of attributable tokens / accepted tasks; mean per-pair saving is descriptive only |
| Provider token semantics | evidence-gated | Versioned exclusive-component normalization; a component relationship is verified only when exercised. Context occupancy versus billed consumption remains UNKNOWN because `step_finish` does not expose `contextTokens` |
| Execution isolation | **VALIDATED (bubblewrap), network shared** | Operator-approved bubblewrap 0.13.1; probes pass for host-file/credential hiding, read-only host, writable workspace, env allowlist, pid isolation and harness execution. Egress filtering is unavailable without an approved proxy |
| Empirical pilot | **READY_FOR_AUTHORIZED_PILOT** | `benchmarks/pilot.toml` validated, offline dry run passed, isolation validated; live evaluation still requires `ASEP_LIVE_EVAL=1` and `ASEP_ACCEPT_SHARED_NETWORK=1` |
| Authorized pilot attempt | **BLOCKED** | One ASEP run completed correctly with 8,293 partial tokens and 3 measured events; the schedule stopped on `accounting unavailable`. No native run or matched pair exists, so no comparison or interval can be computed |
| Live measurements | **PARTIAL, NOT COMPARABLE** | The single run is historical evidence only; nothing is qualified from it |
| Empirical token savings | **EXPERIMENTAL** | AC-14 cannot qualify without authorized, isolated, complete-accounting evidence |

## Sandbox integration closure (S02–S05)

| Evidence | State | Notes |
|---|---|---|
| Executable identity assertions | PORTABLE | Identity via `os.path.samefile`; a controlled `tool` → `tool-real` fixture reproduces the old host-specific failure. No production change |
| Correctness oracle execution | SANDBOXED | `_run_pytest_oracle` executes inside bubblewrap; authoritative tests are read-only, model files are the only writable inputs, private HOME, env allowlist; fails closed |
| Isolation claim binding | EVIDENCE-BOUND | Signature (binary + mounts) keys the cache; states `validated`/`failed`/`unknown`/`unavailable`; `isolated` comes from a post-initialization marker, never from command construction |
| Sandbox guarantees (probes) | **VALIDATED** | host home and `/tmp` hidden, host read-only, workspace writable, credentials allowlisted, pid namespace isolated, harness executes |
| Runtime smoke (inside sandbox) | **PASS** | Harness version, Python packages, ASEP CLI (`index`/`context`/`filter-output`/`status`), exact recovery (historical `stale` explicit), bridge load in the ASEP arm only |
| Network egress | **SHARED (limitation)** | Bubblewrap alone cannot filter egress; no approved proxy exists. `complete=false`; no complete security isolation is claimed |
| Empirical readiness | **READY_FOR_AUTHORIZED_PILOT** | Execution environment verified; live evaluation still requires `ASEP_LIVE_EVAL=1` and `ASEP_ACCEPT_SHARED_NETWORK=1` |

## Runtime equivalence and acceptance (S06–S07)

| Evidence | State | Notes |
|---|---|---|
| Smoke vs live environment | EQUIVALENT | Same mounts/env policy: no repository bind, no source-tree `PYTHONPATH`; absolute interpreter paths preserved; editable package and interpreter root read-only |
| Runtime probes | **MANDATORY, VALIDATED** | `harness_version`, `python_runtime`, `asep_cli`, `context_delivery`, `tool_filter`, `recovery`, `bridge_operation`, `arm_separation` all true |
| Offline bridge fixture | **VERIFIED** | The installed bridge code transforms a tool result (`asep-filtered:`) and preserves the failure under a stand-in harness context. This is not plugin loading and not a model-driven callback |
| OpenCode plugin loading | **VERIFIED** | The real harness loads the ASEP project plugin in the ASEP arm only; the native arm has none. Loading does not prove a callback ran |
| Model-driven callback | **UNKNOWN** | Only an authorized live pilot can establish that a model turn invokes the bridge. No mock harness is counted as evidence |
| Mandatory probe set | **ENFORCED** | All eight probes are required; missing, unproven, skipped or empty evidence blocks readiness and both live paths |
| Validation identity | BOUND | Signature includes binary, mounts, interpreter/version, harness, Bun, env allowlist and the effective passthrough names; runtime evidence carries its signature and stale or unidentified evidence is rejected |
| Passthrough confidentiality | **NAMES ONLY** | Permitted variable names enter the signature; their values, which may be credentials, do not |
| Skipped probes | **NEVER PASS** | A `None`/skipped runtime probe blocks readiness and both live paths as `runtime_unvalidated` |
| Live gate parity | **ENFORCED** | Configured pilot and ad-hoc live execution use the same runtime acceptance; rejected execution never invokes the model runner |
| Shared network | **LIMITATION, ACCEPTED EXPLICITLY** | `ASEP_ACCEPT_SHARED_NETWORK=1` is required in addition to `ASEP_LIVE_EVAL=1`; `complete=false` |
| Remote CI (baseline `0347061`) | **SUCCESS** | GitHub Actions `verify` run `48356865347`; uncommitted changes are not covered |
