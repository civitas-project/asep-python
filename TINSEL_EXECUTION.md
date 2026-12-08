# ASEP Redesign — Tinsel Alpha Free execution contract

**Target:** OpenCode `tinsel-alpha-free` in the existing ASEP repository.
**Purpose:** execute the approved Python redesign, not create a new architecture.
**Scope:** all locally feasible M0–M7 work. Live integration and empirical optimization certification require separate evidence.

## 1. Authority and mission

Read `docs/redesign/IMPLEMENTATION.md` and `docs/redesign/ASEP_IDDE_FINAL_DECISIONS.md` once. Read `ARCHITECTURE.md` sections 0–2, 10, 13–15, then read only the relevant technical sections when starting each slice. If these files are elsewhere, locate their exact names in the repository. If absent, do not invent the specification.

The final IDDE decisions are binding; the architecture elaborates them; the implementation document defines delivery. This execution contract only governs this coding session. It does not introduce a new ASEP product protocol. Respect native permissions and higher-priority instructions. Record any conflicting obsolete project-owned legacy policy and migrate it only within authorized scope. Do not alter global instructions.

Implement ASEP as a Python Universal Context Efficiency Layer with the Context Engine as its central compilation mechanism. The primary objective is reducing **total task-level model tokens**, including failures, retries and optimization overhead, subject to context integrity, task correctness, security, and privacy. Do not trade these constraints for token savings. Final decision 4.5 is Evidence-driven Constrained Improvement, not Weighted Composite Score.

Do not design another agent harness, orchestrator, scheduler, provider proxy, mandatory engineering protocol, or Rust-to-Python line-by-line port. Retain native harness control. Use Python business logic, a synchronous typed functional core, a modular monolith, SQLite, explicit I/O boundaries, uv, Ruff, pytest/Hypothesis and strict core typing. Use thin JS/TS only where the host SDK requires it. Choose compatible dependencies and record actual versions. No speculative abstractions.

## 2. Execution discipline (mandatory)

You are the implementing agent. Do the work using repository and terminal tools, not merely describe it.

1. Begin with `git status --short`, the current branch, repository root listing, manifests, existing tests, and relevant legacy paths. Record existing user changes. Do not reset, overwrite or clean them. Do not push, publish, or modify unrelated configuration. Preserve the legacy version in existing Git history or an authorized safe archive. No destructive migration without confirmed preservation.
2. Maintain **one compact implementation ledger**, e.g. `docs/redesign/IMPLEMENTATION_STATUS.md`. Include a row for M0–M7 and AC-01–AC-16, subdividing a row when it contains independent requirements. Each row must record status, source requirement, concrete implementation path, test node(s), command/exit status and evidence location or exact blocker. Initialize all rows `NOT_RUN`. Allowed states: `NOT_RUN`, `IN_PROGRESS`, `PASS`, `FAIL`, `BLOCKED`, `EXPERIMENTAL`. For AC-14, inconclusive or missing empirical evidence means experimental/off, never pass.
3. Select the next smallest actionable slice in dependency order. Read its applicable specification. Define its real inputs, outputs, failure behavior and required tests. Implement the complete path through core, application, appropriate adapter and public interface where relevant. Do not create all directories or empty modules up front.
4. For new behavior, write behavioral tests first when practical and observe a meaningful failure before implementing; for defect repairs, reproduce RED, fix root cause, then show GREEN. If RED is impractical, record why and exercise the actual negative path. A missing-import failure alone is not evidence that a test detects incorrect behavior. Verify existing behavior and regressions, not just new API shape. Use real temporary files/SQLite/subprocesses where appropriate; mock only external boundaries, never the behavior being certified.
5. Run targeted tests, inspect their output and the diff, then update the ledger. Run integrated milestone gates before declaring that milestone PASS. Run the full suite at significant integration boundaries and final qualification, not after every edit. If a gate fails, reproduce narrowly, inspect, change the implementation or fix a demonstrably incorrect test with rationale, and rerun. Do not repeat the same unsuccessful attempt unchanged.
6. Continue to the next actionable slice. Do not stop after a plan, scaffold, green smoke test, single milestone, README, or progress report. A blocked live host does not block independent local work. Missing prerequisites must be identified specifically, not assumed. Do not impose arbitrary step/time limits. If a genuine tool/context limit interrupts execution, retain the ledger with the exact next command and all incomplete rows; resume it rather than starting over. Only claim completion for the verified scope.

Anti-shortcut rules:

- No fake success, fabricated logs, invented measurements, placeholder functions, hardcoded fixture answers, blanket exception swallowing, unconditional success, or production stubs passed as implementations. An explicitly disabled unsupported integration may return an honest unsupported result.
- No silently skipping tests, weakening assertions, deleting regression coverage, xfail/skip to conceal failures, making checks non-failing, or excluding broken modules from quality gates. Document any genuinely obsolete legacy tests that are removed and what replaces relevant behavioral coverage.
- Do not count successful import, `--help`, type checking, mock host response or reduced output bytes as evidence of end-to-end correctness, live integration, or token savings.
- Do not treat an empty search, unknown parser, missing telemetry, denied reference, or partial result as success. Do not make security checks optional to pass tests.
- Use native tools directly. Avoid delegation by default; only delegate independent non-overlapping work if genuinely beneficial and allowed. No delegation chains or repeated status polling.
- Do not read `vendor/`, generated directories or all legacy docs. Read relevant files and tests. Keep only the current slice, binding constraints, changed paths, evidence and next action in the working checkpoint. Do not expose secrets in logs or send source to other providers.

## 3. Mandatory implementation order and milestone gates

Use architecture section 13 as the canonical roadmap. The following gates are mandatory refinements, not replacements for the full requirements.

### M0 — Foundation and baseline (AC-01, AC-09, AC-13, AC-15, AC-16 foundations)

- Inventory real legacy paths against architecture section 12. Record retain/port/redesign/retire, corresponding tests, and why. Reuse useful source intelligence algorithms and fixtures, not obsolete governance.
- Establish installable Python package, `pyproject.toml`, `uv.lock`, package entry point, strict core typing, import-boundary test, typed information/evidence/usage contracts and explicit authorization policy. Select minimum Python version from actual compatible dependency availability; use the blueprint default unless evidence requires a change.
- Build an offline baseline runner with task manifest, oracle, model/harness/version/conditions and telemetry availability. Do not invent native baseline results.
- Gate: clean locked sync, CLI smoke, passing pure core/import/security tests, baseline fixture actually runnable, legacy preserved and user changes untouched.

### M1 — Source intelligence (AC-02, AC-03, AC-04, AC-09)

- Implement authorized scoped discovery, ignore/size/symlink/special-file rules, content-digest versions, stable byte reads, Python AST extraction, lexical fallback, incremental indexing and CLI exact retrieval. Unsupported syntax/languages and unresolved edges remain explicit.
- Tests: actual UTF-8/non-UTF-8 range behavior, nested/duplicate names, syntax error, stable order, edit/delete/rename, missed watcher, concurrent source modification, path escape, symlink and cross-root access. Check unchanged sources are not needlessly reparsed. Prove stale data cannot be returned as current.
- Gate: CLI reads real temporary files/symbols correctly; changed files invalidate old index; denied scope never exposes data. No claim of sound whole-program dependency resolution.

### M2 — Context compiler and evidence filters (AC-03, AC-04, AC-05, AC-06, AC-08, AC-09)

- Implement ContextRequest -> selection -> fidelity L0–L4 -> ContextBundle, with provenance, source versions, scope, recovery refs, budget accounting, omitted/unknown coverage and sufficiency status. Use exact excerpts for high-risk edits; do not substitute summaries for original code. Merge overlapping spans; deterministic ranking/rendering; conservative admission and bypass where recovery, format or benefit is unknown.
- Implement `asep context`, `asep recover` and shared CLI/MCP use cases. MCP uses the official compatible SDK; actual stdio initialize/tools/list/call tests, bounded schema, authorized roots and no protocol pollution. Do not trust workspace identity supplied by the model.
- Implement known pytest/compiler/Git output transformations using actual structured status. Preserve exit/signal/truncation, material errors/warnings, relevant evidence and authorized original. Unknown/malformed/sensitive/unrecoverable input passes through or is denied according to policy. Do not rerun commands to reconstruct output.
- Tests: all fidelity levels; exact original byte/range recovery; changed/expired/denied refs; insufficient budget returns partial (never silent truncation); small/unknown input bypass; property tests for stable rendering, deduplication and byte reconstruction; failing tool output retains real failure and warning information.
- Gate: actual CLI/MCP calls through shared policies; context can be reduced and recovered without loss of authoritative bytes or security. Do not claim measured token savings yet.

### M3 — Persistent context (AC-02, AC-03, AC-07, AC-09, AC-10)

- Implement per-workspace SQLite persistence, coherent transactions/generations, checkpoint lifecycle, version/policy invalidation, authorized snapshots only, retention/purge and corruption handling. Do not duplicate all transcripts by default. Use bounded concurrency and owned connections.
- Tests: process restart, stale checkpoint, retention/permission change, concurrent reader/writer, injected transaction failure/rollback, missing/corrupt snapshot, cross-workspace forged ref, expiration/purge. Test atomic publication and recovery; a new version must never be paired with old spans.
- Gate: actual restart and transaction tests pass; old version is exact and labeled historical, or recovery reports unavailable. Authorized native behavior survives optimization failure; security denial never falls back to unauthorized access.

### M4 — OpenCode reference integration (AC-06, AC-10, AC-11, AC-12)

- Inspect installed OpenCode version and current official SDK/API docs. Implement a version-aware thin bridge; Python owns policy, not JS/TS. Record which hook/operation is documented, fixture-tested, live-verified, unsupported or disabled. Do not assume V1/V2 parity.
- Implement `doctor`, project-scoped dry-run installation, ownership manifest, backups, idempotent install/uninstall and conflict-safe rollback. Preserve models/providers, permissions, existing plugins/MCP servers and unrelated user edits. No global edits. Timeout, invalid payload, duplicate event or unavailable Python must safely fall back where authorized.
- Tests: versioned fixture contracts, timeout and malformed payload, duplicate transformation, config conflicts and user edits, repeated install/remove, rollback, packaged bridge resources. Run a real isolated OpenCode smoke if available and authorized; otherwise provide exact probe commands and mark live capabilities unverified.
- Gate: fixture and actual live evidence clearly separated. Enable no unverified automatic hook. T0–T3 are capability-specific, not blanket support levels.

### M5 — Adaptive context and optimization (AC-04, AC-06, AC-07, AC-08, AC-10, AC-13, AC-14)

- Implement bounded dependency expansion (including cycles and unresolved relations), scoped handoff, checkpoint augmentation of native compaction, stable cache-aware rendering and bounded deterministic offloading. Handoff transfers evidence only; native harness retains scheduling. No stale or repeated injection. Freshness beats cache reuse.
- Tests: cycles/limits, ambiguous relations, high-risk scope expansion, partial budget, changed source/policy, unauthorized recipient, deterministic rendering and repeated output with different attempt status. No double transformation. Include ablation/measurement runner.
- Gate: deterministic behavior and risk constraints pass. Optional model-based or automatic transformations remain off/experimental until supported, authorized and empirically justified. Do not build speculative external AI pipelines.

### M6 — Cross-harness compatibility (AC-06, AC-07, AC-10, AC-11, AC-12)

- Implement shared CLI/MCP baseline and documented, version-aware adapters for Claude Code, Antigravity and Codex; verify actual supported surfaces, event schemas and permissions against official documentation. Explicitly support only operations that really exist. Do not abuse block/stop/error hooks to simulate filtering. No universal proxy.
- Tests: versioned fixtures, native-compatible responses, denial/fallback, config lifecycle and isolated real probes when available. An unavailable runtime blocks certification of that capability, not unrelated local work.
- Gate: per-harness capability matrix lists version, surface, operation, evidence and state. Fixture tests never imply live parity. No empty adapter marked complete merely because it imports.

### M7 — Qualification, migration and packaging (all AC-01–AC-16)

- Audit all requirements against actual implementation and tests. Close any failed or incomplete deterministic row by implementing missing behavior, not by editing the ledger to PASS.
- Retire superseded first-party Rust product and legacy protocol from active runtime/build only after legacy preservation and replacement of selected functionality. Preserve license/attribution, user changes and unrelated config. No compatibility obligation to obsolete CLI/protocol. Keep the approved redesign documents and concise new usage/installation/privacy docs.
- Build wheel and sdist; install built wheel into a clean isolated environment, not editable source; exercise CLI, real context/recover and MCP transport plus packaged bridge assets. Verify Python package does not require first-party Rust. Test available supported interpreters; do not advertise untested OS/version support.
- Run controlled matched native vs native+ASEP evaluation if authorized and available. Count primary, subagents, compaction, optional inference and failed attempts/retries. Cached input is not added twice; reasoning is not added twice if included in output. Distinguish measured/estimated/unavailable. Compare correctness/success and token consumption under comparable conditions, including cold/warm, overhead, resource metrics and uncertainty. No weighted composite or fabricated baseline. If missing/negative/inconclusive evidence, keep relevant optimization experimental/off and mark certification accordingly. Do not invoke paid APIs without authorization.

## 4. Final deterministic checks and evidence

Run, adapting only where the actual selected compatible tooling requires it:

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict src/asep/core
uv run pytest -q
uv build
uv run asep --help
```

Also execute the isolated built-package smoke, actual MCP protocol test, integration fixture suites, security/property/concurrency tests and applicable host probes specified above. Record exact commands, actual exit codes, environment/version, concise results and reproducible evidence. Record skipped tests and why; no mandatory acceptance case passes if it was skipped. Do not weaken these checks to produce a green result. All locally feasible mandatory deterministic checks must pass for a full deterministic implementation claim.

Before finishing, compare the complete working tree diff against initial status, architecture section 14, and the implementation ledger. Check each AC-01 through AC-16 separately; a test count does not prove coverage. Inspect every new production path for placeholders, unsafe fallback, hidden failures, missing authorization and unverified automatic activation. Check the acceptance ledger against actual test paths and results. Keep one compact implementation evidence report (the ledger can serve this purpose), one capability matrix and necessary usage docs; no new mandatory user protocol or redundant status files.

## 5. Stop condition and report

Stop only if all locally feasible work is integrated and verified, or genuinely no further actionable work can proceed. Report actual status; never claim a full release or verified savings if required live probes or empirical evidence are missing.

```text
Implementation outcome: IMPLEMENTED / PARTIAL / BLOCKED (precise scope)
Milestones: M0–M7, each with status and evidence
Acceptance: AC-01–AC-16, each with status and evidence
Deterministic checks: command | exit code | result | evidence
Runtime capabilities: harness/version/surface | fixture | live | enabled/disabled
Token evaluation: actual / estimated / unavailable | baseline | success rates | conclusion
Migration: preserved / ported / redesigned / retired; user data/config preservation
Remaining work: exact requirement, failing test or external blocker, next reproducible action
Changed files: concise diff summary
```

Deterministic implementation status, live compatibility certification and optimization acceptance are separate. A green local suite is not empirical proof of token reduction. `BLOCKED` requires a specific verified dependency/permission/tool/runtime problem; ordinary bugs are actionable failures, not excuses. No push, publication, global config edit or paid execution without authorization.

**Start now with M0. Do not return a new plan. Perform the first repository inspection, maintain the ledger, and implement successive slices until the stop condition is genuinely met.**
