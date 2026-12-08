# ASEP implementation ledger

Plan: `TINSEL_EXECUTION.md` (redesign execution contract). Binding specs:
`docs/redesign/ASEP_IDDE_FINAL_DECISIONS.md`, `docs/redesign/ARCHITECTURE.md`,
`docs/redesign/IMPLEMENTATION.md`.

States: `NOT_RUN`, `IN_PROGRESS`, `PASS`, `FAIL`, `BLOCKED`, `EXPERIMENTAL`.
AC-14 stays `EXPERIMENTAL` without measured empirical evidence; never `PASS`.

## Environment baseline (M0, 2026-12-08)

- Workspace at start: only `ASEP_PYTHON_REDESIGN_v1.0.0.zip` (sha256
  `7b5a031c469508631487653da6b7fa86e7fef14ec206568278276ddd5958a819`) and
  `TINSEL_EXECUTION.md` (sha256
  `06ee21b32609078febb01588173cb048fd53dd0dff365f704481ef472c35c13d`).
  No git repository, no legacy Rust sources, no manifests present.
- Preserved: the zip stays untouched at repo root as the legacy/spec archive;
  the three spec documents were extracted to `docs/redesign/`. No user changes
  existed to overwrite. Global config under `~/.config/opencode/` untouched.
- Interpreters: system CPython 3.14.8; uv 0.13.9; CPython 3.12 selected as
  minimum per blueprint default (`.python-version` = 3.12).

## Legacy disposition inventory (ARCHITECTURE §12 vs actual workspace)

| Legacy path (ARCH §12) | Present here? | Disposition |
|---|---|---|
| `crates/source-intelligence/srcwalk/` | No (archive only) | Redesign semantics in `asep.discovery` |
| `crates/source-intelligence/srcidx/` | No | Selective port: Python AST + lexical fallback in `asep.parsers` |
| `crates/source-intelligence/srcdump/` | No | Redesign: fidelity levels in `asep.core.context` |
| `crates/spec-engine/src/context/`, `affected/`, `graph/` | No | Extract algorithms only: bounded traversal in `asep.core.optimization` |
| `crates/spec-engine/src/observability.rs`, `config/budget.rs` | No | Redesign: `asep.core.evaluation` |
| `crates/spec-engine/src/mcp/` | No | Redesign: official Python MCP SDK in `asep.mcp_server` |
| `crates/spec-engine/src/skill/` | No | Selective reuse: conflict-safe installer safety only |
| `agent_protocol/`, `policy/`, `formal/`, `ci/`, traceability etc. | No | Retired product capability; not reproduced |
| `protocol/`, old `skills/`, `AGENTS.md`/`CLAUDE.md`/`GEMINI.md` | No | Retired active legacy policy |
| `docs/CONTEXT_COMPILER*.md` etc. | Referenced (ARCH §11.1) | Historical evidence only; not token-savings proof |
| `harness/e2e/`, `vendor/`, Rust manifests | No | Retired; no Rust runtime/build dependency |
| Legacy `opencode.json` entries | Global user config exists | Do not reuse/delete; migrate owned entries only |

## Milestones

| ID | Requirement source | Status | Implementation path | Test node(s) | Command / exit | Evidence / blocker |
|---|---|---|---|---|---|---|
| M0 | TINSEL §3 M0; ARCH §13 | NOT_RUN | — | — | — | — |
| M0.1 package/lock/entry point | ARCH §2.1 | NOT_RUN | `pyproject.toml`, `uv.lock` | `tests/test_cli.py::test_help` | — | — |
| M0.2 typed contracts + auth policy | ARCH §3, §10 | NOT_RUN | `src/asep/core/information.py` | `tests/test_core_information.py` | — | — |
| M0.3 import boundary | AC-01 | NOT_RUN | `src/asep/core/*` | `tests/test_import_boundary.py` | — | — |
| M0.4 offline baseline runner | ARCH §11 | NOT_RUN | `benchmarks/run_offline.py` | `tests/test_baseline_runner.py` | — | — |
| M1 | TINSEL §3 M1; ARCH §4 | NOT_RUN | — | — | — | — |
| M1.1 scoped discovery/ignore/symlink/size | ARCH §4 | NOT_RUN | `src/asep/discovery.py` | `tests/test_discovery.py` | — | — |
| M1.2 Python AST + lexical fallback | ARCH §4 | NOT_RUN | `src/asep/parsers.py` | `tests/test_parsers.py` | — | — |
| M1.3 incremental index, atomic generation | ARCH §4, §6 | NOT_RUN | `src/asep/storage.py`, `src/asep/application.py` | `tests/test_indexing.py` | — | — |
| M1.4 CLI exact retrieval | ARCH §8 | NOT_RUN | `src/asep/cli.py` | `tests/test_cli.py` | — | — |
| M2 | TINSEL §3 M2; ARCH §5, §7.1 | NOT_RUN | — | — | — | — |
| M2.1 fidelity L0–L4 + bundle/budget | ARCH §3.1, §5 | NOT_RUN | `src/asep/core/context.py` | `tests/test_context.py` | — | — |
| M2.2 recover protocol | ARCH §3.1 | NOT_RUN | `src/asep/application.py` | `tests/test_recover.py` | — | — |
| M2.3 evidence-preserving filters | ARCH §7.1 | NOT_RUN | `src/asep/core/optimization.py` | `tests/test_tool_filter.py` | — | — |
| M2.4 CLI/MCP shared use cases | ARCH §8 | NOT_RUN | `src/asep/mcp_server.py` | `tests/test_mcp.py` | — | — |
| M3 | TINSEL §3 M3; ARCH §6 | NOT_RUN | — | — | — | — |
| M3.1 SQLite persistence/transactions | ARCH §6 | NOT_RUN | `src/asep/storage.py` | `tests/test_persistence.py` | — | — |
| M3.2 checkpoints/retention/purge/corruption | ARCH §6 | NOT_RUN | `src/asep/core/lifecycle.py` | `tests/test_persistence.py` | — | — |
| M4 | TINSEL §3 M4; ARCH §9 | NOT_RUN | — | — | — | — |
| M4.1 OpenCode thin bridge (V2/V1) | ARCH §9 | NOT_RUN | `bridges/opencode/index.ts` | `tests/test_opencode_bridge.py` | — | Installed OpenCode 2.4.5 probed |
| M4.2 doctor/install/uninstall/rollback | ARCH §9.1 | NOT_RUN | `src/asep/installer.py` | `tests/test_installer.py` | — | Project scope only |
| M5 | TINSEL §3 M5; ARCH §5, §7.2–7.3 | NOT_RUN | — | — | — | — |
| M5.1 bounded dependency expansion | ARCH §5 | NOT_RUN | `src/asep/core/optimization.py` | `tests/test_context.py` | — | — |
| M5.2 scoped handoff | ARCH §7.3 | NOT_RUN | `src/asep/application.py` | `tests/test_handoff.py` | — | Evidence only |
| M5.3 stable cache-aware rendering | ARCH §5, §7.2 | NOT_RUN | `src/asep/core/context.py` | `tests/test_context.py` | — | — |
| M5.4 ablation/measurement runner | ARCH §11 | NOT_RUN | `benchmarks/run_offline.py` | `tests/test_baseline_runner.py` | — | — |
| M6 | TINSEL §3 M6; ARCH §9 | NOT_RUN | — | — | — | — |
| M6.1 Claude Code adapter | ARCH §9 table | NOT_RUN | `src/asep/hooks.py` | `tests/test_hooks.py` | — | `claude` binary absent: live BLOCKED |
| M6.2 Codex adapter | ARCH §9 table | NOT_RUN | `src/asep/hooks.py` | `tests/test_hooks.py` | — | Codex 0.166.0 present; no model call authorized |
| M6.3 Antigravity adapter | ARCH §9 table | NOT_RUN | `src/asep/hooks.py` | `tests/test_hooks.py` | — | Binary absent: live BLOCKED |
| M7 | TINSEL §3 M7; ARCH §11–15 | NOT_RUN | — | — | — | — |
| M7.1 full deterministic gates | TINSEL §4 | NOT_RUN | — | whole suite | — | — |
| M7.2 wheel/sdist isolated install smoke | ARCH §13 M7 | NOT_RUN | `pyproject.toml` | manual evidence below | — | — |
| M7.3 matched live evaluation | ARCH §11, AC-14 | NOT_RUN | `src/asep/core/evaluation.py` | `tests/test_evaluation.py` | — | No authorized paid/live budget |

## Acceptance criteria (ARCH §14)

| ID | Requirement | Status | Implementation path | Test node(s) | Command / exit | Evidence / blocker |
|---|---|---|---|---|---|---|
| AC-01 | Core imports no harness/SDK/storage/transport | NOT_RUN | `src/asep/core/*` | `tests/test_import_boundary.py` | — | — |
| AC-02 | Incremental coherent index; stale/delete/rename/unsupported explicit | NOT_RUN | discovery/parsers/storage | `tests/test_indexing.py` | — | — |
| AC-03 | Exact authorized recovery + historical version; unavailable detected | NOT_RUN | `src/asep/application.py` | `tests/test_recover.py` | — | — |
| AC-04 | Budget respects constraints, partial signalled, bounded expansion | NOT_RUN | `src/asep/core/context.py` | `tests/test_context.py` | — | — |
| AC-05 | Tool filter retains status/errors/recovery; unknown bypass | NOT_RUN | `src/asep/core/optimization.py` | `tests/test_tool_filter.py` | — | — |
| AC-06 | Stable rendering/refs, no stale reuse, no duplicate injection | NOT_RUN | context/optimization | `tests/test_context.py`, `tests/test_tool_filter.py` | — | — |
| AC-07 | Persistent state + scoped handoff survive restart; no scheduling | NOT_RUN | lifecycle/application | `tests/test_persistence.py`, `tests/test_handoff.py` | — | — |
| AC-08 | Deterministic default; optional model path off; accounting includes it | NOT_RUN | optimization/evaluation | `tests/test_evaluation.py` | — | Model path: EXPERIMENTAL/off |
| AC-09 | Denied cross-workspace/ref/path/symlink/secret; injection containment | NOT_RUN | information/discovery/application | `tests/test_security.py` | — | — |
| AC-10 | Timeout/corruption/concurrency degrade safely; denial never bypassed | NOT_RUN | application/storage/bridge | `tests/test_persistence.py`, `tests/test_opencode_bridge.py` | — | — |
| AC-11 | Per-adapter fixture/live evidence by version; no assumed parity | NOT_RUN | hooks/installer/doctor | `tests/test_hooks.py` | — | Live: OpenCode probe only; others BLOCKED |
| AC-12 | Idempotent installer, dry-run, rollback; unrelated config preserved | NOT_RUN | `src/asep/installer.py` | `tests/test_installer.py` | — | — |
| AC-13 | Provider-aware accounting, failures, missing usage, no double count | NOT_RUN | `src/asep/core/evaluation.py` | `tests/test_evaluation.py` | — | — |
| AC-14 | Controlled evaluation benefit; otherwise experimental/off | EXPERIMENTAL | `src/asep/core/evaluation.py`, `benchmarks/` | `tests/test_evaluation.py` | — | No authorized live/paid trial: off |
| AC-15 | Unified Python package; no Rust/governance runtime | NOT_RUN | package | wheel smoke (M7.2) | — | — |
| AC-16 | Milestone evidence; no placeholder features passed | NOT_RUN | this ledger | — | — | — |

## Rulings

- Ruling 2026-12-08: legacy Rust sources are absent from this workspace (only the
  spec archive zip). §12 disposition is recorded from ARCHITECTURE §12 without
  inventing legacy code; selective reuse is reimplemented semantics, not a port.
  Cost if wrong: a present legacy tree elsewhere would need a fresh inventory diff.
- Ruling 2026-12-08: Python 3.12 minimum (blueprint default); tested locally on
  3.12 and 3.14. Cost if wrong: 3.12-only incompatibilities surface in CI matrix.
- Ruling 2026-12-08: MCP via official `mcp` SDK v2 (`MCPServer`), discovered by
  probe (`mcp==2.3.0` on CPython 3.12). Cost if wrong: v1 hosts expecting FastMCP
  naming are unaffected (wire protocol identical; verified by stdio client test).
