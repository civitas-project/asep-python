# ASEP implementation ledger

Plan: `TINSEL_EXECUTION.md` (redesign execution contract). Binding specs:
`docs/redesign/ASEP_IDDE_FINAL_DECISIONS.md`, `docs/redesign/ARCHITECTURE.md`,
`docs/redesign/IMPLEMENTATION.md`.

States: `NOT_RUN`, `IN_PROGRESS`, `PASS`, `FAIL`, `BLOCKED`, `EXPERIMENTAL`.
AC-14 and any live-harness certification without evidence stay
`EXPERIMENTAL`/`BLOCKED`; never `PASS`.

## Environment baseline (M0, 2026-12-08)

- Workspace at start: only `ASEP_PYTHON_REDESIGN_v1.0.0.zip` (sha256
  `7b5a031c469508631487653da6b7fa86e7fef14ec206568278276ddd5958a819`) and
  `TINSEL_EXECUTION.md` (sha256
  `06ee21b32609078febb01588173cb048fd53dd0dff365f704481ef472c35c13d`).
  No git repository, no legacy Rust sources, no manifests present.
- Preserved: both files untouched at repo root (zip = legacy/spec archive);
  spec documents extracted to `docs/redesign/`. No pre-existing user changes
  in this workspace. Global config under `~/.config/opencode/` untouched
  (live probe used an isolated HOME under `/tmp/opencode/asep-live-home`).
- Tooling: uv 0.13.9; CPython 3.12.16 (`.python-version`, minimum) and
  CPython 3.14.8 (wheel smoke + full suite). Local commits only; no push.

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
| M0 | TINSEL §3 M0; ARCH §13 | PASS | `pyproject.toml`, `uv.lock`, core contracts, `benchmarks/run_offline.py` | `tests/test_cli.py`, `tests/test_core_information.py`, `tests/test_import_boundary.py`, `tests/test_baseline_runner.py` | `uv sync --locked` → 0; `uv run asep --help` → 0 | Gate: locked sync, CLI smoke, pure core/import/security tests, runnable baseline fixture, zip preserved byte-identical |
| M1 | TINSEL §3 M1; ARCH §4 | PASS | `src/asep/discovery.py`, `src/asep/parsers.py`, `src/asep/storage.py` publish, `src/asep/application.py:index` | `tests/test_discovery.py`, `tests/test_parsers.py`, `tests/test_indexing.py` | `uv run pytest -q` → 0 (158 tests) | CLI reads real temp files/symbols; edit/delete/rename/missed-watch/concurrent-change tests pass; unchanged not reparsed (spy) |
| M2 | TINSEL §3 M2; ARCH §5, §7.1 | PASS | `src/asep/core/context.py`, `src/asep/core/optimization.py`, `src/asep/cli.py`, `src/asep/mcp_server.py` | `tests/test_context.py`, `tests/test_tool_filter` via `tests/test_core_optimization.py`, `tests/test_recover.py`, `tests/test_mcp.py` | stdio MCP client test → 0 | L0–L4, budget-partial, merged spans, exact recovery, pytest/compiler/git filters with failure preservation; unknown/sensitive/unrecoverable pass through |
| M3 | TINSEL §3 M3; ARCH §6 | PASS | `src/asep/storage.py`, `src/asep/core/lifecycle.py` | `tests/test_persistence.py`, `tests/test_recover.py` | `uv run pytest -q` → 0 | Restart, supersession, stale refs, expiry/purge, corrupt store reported, injected-failure rollback, concurrent readers/writers, cross-workspace isolation |
| M4 | TINSEL §3 M4; ARCH §9 | PASS | `bridges/opencode/index.ts`, `src/asep/installer.py` (doctor/install/uninstall) | `tests/test_opencode_bridge.py`, `tests/test_installer.py`, `tests/test_cli.py` | bun fixture harness → 0; isolated `opencode --standalone debug agents` → plugin load logged, no error; reproducible via `scripts/probe_opencode.sh` | OpenCode 2.4.5 probed; V2 load live-verified; live transform verified scoped (shell tool, pytest format): model quoted the `asep-filtered:` first line, original snapshot recovered exactly via `asep recover blob:…`; automatic hook disabled unless `enabled: true`; project scope only |
| M5 | TINSEL §3 M5; ARCH §5, §7.2–7.3 | PASS | `src/asep/core/optimization.py:expand_dependencies`, `application.build_handoff`, stable `render_text` | `tests/test_context.py`, `tests/test_handoff.py`, `tests/test_baseline_runner.py` | `uv run pytest -q` → 0 | Cycles/bounds/ambiguity, recipient-scoped handoff with versions, deterministic rendering, ablation runner (estimates only) |
| M6 | TINSEL §3 M6; ARCH §9 | PASS (fixture) | `src/asep/hooks.py`, `src/asep/installer.py`, `docs/redesign/CAPABILITY_MATRIX.md` | `tests/test_hooks.py`, `tests/test_installer.py` | `uv run pytest -q` → 0 | Per-harness matrix recorded; live BLOCKED where noted below (claude/antigravity binaries absent; codex present but no authorized model run). Fixture ≠ live parity |
| M7 | TINSEL §3 M7; ARCH §11–15 | PASS (deterministic) | packaging + docs + evaluation core | full suite | gates below | Wheel+sdist built; isolated 3.14 venv install smoke pass; live matched evaluation BLOCKED (no authorized budget) → AC-14 EXPERIMENTAL |

## Acceptance criteria (ARCH §14)

| ID | Requirement | Status | Implementation path | Test node(s) | Command / exit | Evidence / blocker |
|---|---|---|---|---|---|---|
| AC-01 | Core imports no harness/SDK/storage/transport | PASS | `src/asep/core/*` | `tests/test_import_boundary.py` | mypy/ruff → 0 | AST import scan of all core modules |
| AC-02 | Incremental coherent index; stale/delete/rename/unsupported explicit | PASS | discovery/parsers/storage publish | `tests/test_indexing.py`, `tests/test_discovery.py`, `tests/test_parsers.py` | pytest → 0 | Spy-parser reuse test; syntax-error/unsupported explicit |
| AC-03 | Exact authorized recovery + historical version; unavailable detected | PASS | `application.recover`, blob snapshots (opt-in) | `tests/test_recover.py` | pytest → 0 | Non-UTF8 ranges, stale (no data), historical after edit/delete, expired |
| AC-04 | Budget respects constraints, partial signalled, bounded expansion | PASS | `core/context.py`, expansion | `tests/test_context.py`, `tests/test_core_context.py` | pytest → 0 | Atomic admission; omitted refs; cycles/hop bounds |
| AC-05 | Tool filter retains status/errors/recovery; unknown bypass | PASS | `core/optimization.py` | `tests/test_core_optimization.py`, `tests/test_hooks.py` | pytest → 0 | pytest/compiler/git fixtures; sensitive/small/unrecoverable pass |
| AC-06 | Stable rendering/refs, no stale reuse, no duplicate injection | PASS | context render, filter idempotence, bridge dedup | `tests/test_context.py`, `tests/test_core_optimization.py`, `tests/test_opencode_bridge.py` | pytest → 0 | Property tests: rendering stability, span reconstruction |
| AC-07 | Persistent state + scoped handoff survive restart; no scheduling | PASS | lifecycle/storage/handoff | `tests/test_persistence.py`, `tests/test_handoff.py` | pytest → 0 | Restart/supersession; DeniedError outside scope; no spawn/schedule fields |
| AC-08 | Deterministic default; optional model path off; accounting includes it | PASS | optimization/evaluation | `tests/test_core_evaluation.py`, `tests/test_core_optimization.py` | pytest → 0 | No model-based path shipped; deterministic filters only |
| AC-09 | Denied cross-workspace/ref/path/symlink/secret; injection containment | PASS | information/discovery/application | `tests/test_security.py`, `tests/test_core_information.py` | pytest → 0 | Forged refs, symlink escape, secret query, provenance labeling |
| AC-10 | Timeout/corruption/concurrency degrade safely; denial never bypassed | PASS | application/storage/bridge | `tests/test_persistence.py`, `tests/test_opencode_bridge.py` | pytest → 0 | Bridge timeout → native unchanged; corrupt store reported |
| AC-11 | Per-adapter fixture/live evidence by version; no assumed parity | PASS (fixture + OpenCode/agy version live) / BLOCKED (some live) | hooks/installer/`CAPABILITY_MATRIX.md` | `tests/test_hooks.py`, `tests/test_installer.py` | doctor probes → 0 | OpenCode 2.4.5 live load + live scoped transform; antigravity `agy` 1.5.26 version-probed (hook BLOCKED: needs authorized agy session); Codex 0.166.0 version probe; claude live BLOCKED (binary absent) |
| AC-12 | Idempotent installer, dry-run, rollback; unrelated config preserved | PASS | `src/asep/installer.py` | `tests/test_installer.py`, `tests/test_cli.py` | pytest → 0 | Force+backup, tamper refusal, later user edits preserved |
| AC-13 | Provider-aware accounting, failures, missing usage, no double count | PASS | `src/asep/core/evaluation.py` | `tests/test_core_evaluation.py` | pytest → 0 | Subset/disjoint semantics, snapshot dedup, missing ≠ 0 |
| AC-14 | Controlled evaluation benefit; otherwise experimental/off | EXPERIMENTAL | `core/evaluation.py`, `benchmarks/run_offline.py` | `tests/test_evaluation` → `tests/test_core_evaluation.py`, `tests/test_baseline_runner.py` | offline runner → 0 | No controlled multi-trial evaluation. Offline ablation: estimated tokens, byte ratios 0.24/0.27. Live pilot n=1 pair (free model): native 11,789 vs ASEP 11,896 tokens — inconclusive/no reduction; see benchmarks/pilot-live-n1.json. Optimizations remain off/experimental |
| AC-15 | Unified Python package; no Rust/governance runtime | PASS | `pyproject.toml`, hatchling, `uv.lock` | wheel smoke (below) | `uv build` → 0 | Wheel+sdist; sdist→wheel build verified; no Rust toolchain needed |
| AC-16 | Milestone evidence; no placeholder features passed | PASS | this ledger + `CAPABILITY_MATRIX.md` | — | — | Every row above names path + test node + command |

## Final deterministic gates (2026-12-08)

| Command | Exit | Result |
|---|---|---|
| `uv sync --locked` | 0 | lockfile consistent |
| `uv run ruff check .` | 0 | clean |
| `uv run ruff format --check .` | 0 | clean (45 files) |
| `uv run mypy --strict src/asep/core` | 0 | clean (6 core files) |
| `uv run pytest -q` | 0 | 158 passed (CPython 3.12); also 158 passed on CPython 3.14 against the installed wheel |
| `uv build` | 0 | `dist/asep-1.0.0.tar.gz` + `dist/asep-1.0.0-py3-none-any.whl` (wheel-from-sdist verified) |
| `uv run asep --help` | 0 | all subcommands listed |
| isolated wheel smoke (clean 3.14 venv, `/tmp/opencode/asep-wheel-smoke`) | 0 | CLI context/recover, MCP initialize/list/call, packaged bridge resource == installed file, doctor probe |
| `python3 benchmarks/run_offline.py` | 0 | oracles pass; `token_evidence=estimated-not-measured` |
| isolated OpenCode load probe (`--standalone debug agents`, isolated HOME) | 0 | `loading plugin .../.opencode/plugins/asep` logged, no error (default and `enabled:true`) |
| live OpenCode transform probe (free model, archived standalone run) | 0 | model quoted `asep-filtered:` first line (omitted_lines=78, failure retained); `asep recover blob:…` returned exact 5,755-byte original |
| live matched pilot (n=1/arm, free model, provider-reported tokens) | 0 | native 11,789 vs ASEP 11,896 — inconclusive; AC-14 unchanged EXPERIMENTAL |

## Rulings

- 2026-12-08: legacy Rust sources absent from this workspace (only spec
  archive zip). §12 disposition recorded from ARCHITECTURE §12 without
  inventing legacy code; "port" = reimplemented semantics. Cost if wrong:
  a legacy tree elsewhere would need a fresh inventory diff.
- 2026-12-08: Python 3.12 minimum (blueprint default); verified on 3.12
  and 3.14. Cost if wrong: older interpreters unsupported by design.
- 2026-12-08: MCP via official `mcp` SDK v2 (`MCPServer`, `mcp==2.3.0`
  locked). SDK v2 ignores unknown tool arguments instead of rejecting the
  forged `workspace` arg; safety holds because the workspace is bound at
  launch and results stay in that scope (asserted in `tests/test_mcp.py`).
- 2026-12-08: tool-result transformation requires a retained original
  (opt-in snapshot); without it the native result passes through unchanged.
  Cost: bridge transforms nothing until the user enables snapshots — by design.
- 2026-12-08: small-original bypass (≤1 KiB) escalates L2/L3 items to full
  file L4 in context bundles; tool filters pass small output through.

- 2026-12-08 (independent review fix pass): symlinked state/installer paths
  refused (purge/blob/install writes), blob recovery requires a tracked DB
  row + re-authorization, sensitive tool output is never snapshotted,
  republish drops stale relations, pytest counts are never fabricated,
  compiler notes preserved, git transform only when shorter, non-UTF8
  context bodies are labeled base64 (exact), unknown-coverage truncation
  is marked, CLI context exits 2 on blocked/unknown, installer uninstall
  verifies owned-entry presence, bridge reports honest failure status,
  core authorization decisions are pure (no FS I/O). Regression coverage:
  `tests/test_review_fixes.py` plus bridge V1/V2-error harness modes.

## Stabilization addendum (2026-12-08, directive baseline 636a701)

Full audit trail: `docs/redesign/STABILIZATION_LEDGER.md`. Headline changes:

- A06/A07 (security): dirfd/O_NOFOLLOW contained reads and installer
  writes; blob recovery bound to (digest, ref) associations (schema v2
  migration from v1 verified by test).
- A08/A09: checkpoint text framed as untrusted data at one choke point;
  OpenCode session-system and Antigravity injectSteps injection disabled;
  handoff scope now filters checkpoint/unknown and recomputes sufficiency.
- A01–A05/A12–A15: sufficiency downgrades on truncation/missed mandatory
  evidence; rank-limit omissions explicit; budget accounts complete
  rendered surfaces (text + JSON); tool classification corroborated by
  command identity or validated structure; net-benefit gate includes the
  recovery wrapper; snapshots only for transformed output, retained before
  exposure.
- Indexing: parser-version-aware reuse, incomplete-discovery withholding
  of removals, production reverify + base-generation publishing,
  tokenize-based signature spans.
- Performance (pyperf, 120-file fixture): index_warm 110.6→79.9 ms,
  context_lexical 324.5→140.7 ms (FTS5), context_anchor 274.9→128.3 ms.
- Infrastructure: mypy strict extended to all of `src/asep`; pytest-cov
  branch coverage configured (76% total; CLI/MCP subprocess surfaces 0%
  in-process); Hypothesis state machines (3 lifecycles); pip-audit clean;
  GitHub Actions workflow; targeted mutmut on the pure core (see ledger
  MUT row); paired evaluation harness `benchmarks/eval_paired.py`
  (dry-run validated; live requires ASEP_LIVE_EVAL=1 authorization).

Revised acceptance after stabilization: AC-01–AC-13 and AC-15–AC-16 PASS
with the stronger evidence above; AC-11 remains PASS(fixture)/BLOCKED
(live per-harness probes unchanged except A08 downgrades recorded in
CAPABILITY_MATRIX.md); AC-14 remains EXPERIMENTAL (no authorized
multi-trial live evaluation; optimizations stay off by default).

## Final correctness closure (2026-12-09, directive baseline 2e51f84)

Full audit trail: `docs/redesign/STABILIZATION_LEDGER.md` (C01–C06
addendum).

- **C01** workflow-level `UV_PYTHON: ${{ matrix.python-version }}` moved to
  `jobs.verify.env`; `actionlint` clean. Remote CI is **not** claimed until
  both matrix jobs actually pass on GitHub.
- **C02** direct anchor dependencies are now mandatory evidence; mandatory
  status survives candidate dedup and per-span merging; a dropped mandatory
  item prevents SUFFICIENT; `budget-unsatisfiable` survives diagnostic
  truncation. Deeper dependencies stay optional.
- **C03** FTS coverage is tracked per `(ref_id, version_digest,
  generation)` in `fts_coverage`; backfill publishes only digest-verified
  bodies under the expected generation with an in-transaction identity
  recheck; search falls back to the authorized exhaustive scan whenever
  coverage cannot be proven.
- **C04** existing blobs are integrity-verified and repaired explicitly;
  purge commits retention before unlinking, and unlinks under a write-lock
  recheck so a concurrent retain cannot dangle.
- **C05** oracle-owned fixtures live outside the writable task scope;
  unexpected modifications are an integrity failure; the oracle runs only
  authoritative tests against model-owned mutable files. A subprocess in a
  temp dir is **not** treated as a sandbox: the security predicate stays
  UNKNOWN.
- **C06** schedule validation against the planned pairs, strict usage
  parsing, interrupted streams marked incomplete, per-workload
  correctness separated from aggregate, paired-bootstrap uncertainty
  required, ASEP-arm transformation evidence required, isolation never
  defaulted, raw records persisted in the JSON report.

Final gates: locked sync 0; ruff check/format 0 (65 files); mypy strict 0
(16 files); `actionlint` 0; **350 passed**, branch coverage 79%;
`pip-audit` 0; `uv build` 0; wheel-from-sdist 0; Python 3.14.10 wheel venv
full suite + CLI smoke pass; Bun 1.4.5 bridge fixtures 6/6; paired-eval
dry run 0 with AC-14 EXPERIMENTAL. Same-host pyperf A/B (loaded host):
warm index 71.1 vs 76.7 ms, anchor 116.7 vs 112.2 ms, lexical 136.0 vs
133.5 ms baseline — within noise, no material regression. Targeted
mutation on `core/context.py`:
133/224 killed (`admit_items` fully killed; survivors are
rendering/tie-break mutants, many equivalent).

Qualifications: deterministic correctness **QUALIFIED**; live harness
compatibility **PARTIAL**; empirical token efficiency **NOT QUALIFIED**
(AC-14 EXPERIMENTAL). No commit/push.

## Qualification readiness (2026-12-09, directive baseline `f6d0db2`)

Full audit trail: `docs/redesign/STABILIZATION_LEDGER.md` (D01–D05
addendum).

- **D01** context snapshot acquisition, FTS coverage validation and FTS
  narrowing are bound to one generation inside a single read transaction;
  a mismatch falls back to authorized exhaustive retrieval. Backfill plans
  read generation and uncovered sources from one snapshot.
- **D02** blob reclamation is recoverable: a durable pending-deletion
  queue, bounded directory reconciliation for untracked managed files, and
  per-digest reference rechecks under the write lock. Counts separate
  reclaimed bytes from pending cleanup.
- **D03** the paired bootstrap now estimates the primary objective
  (attributable tokens / accepted completed tasks) with workload-stratified
  pair resampling; mean per-pair percentage saving is descriptive only.
- **D04** interrupted bytes are preserved, stream completeness gates usage
  completeness, token semantics require a known harness version plus
  exercised subset evidence, configuration equivalence is recorded, and
  runtime capability is evidence. Isolation remains **UNKNOWN**: bwrap is
  available but not validated or used.
- **D05** optimization evidence is per mechanism (`verified`,
  `bypass_intentional`, `unavailable`, `failure`, `unknown`). A correct
  bypass is not a failure, and one mechanism never generalizes to the
  architecture.

Pilot: `benchmarks/pilot.toml` (pinned harness v2.4.5, explicit free model,
3 trials x 4 workloads, budgets, complete-usage accounting, machine-readable
artifacts). **No live model calls were authorized or made.**

Final gates: locked sync 0; ruff check/format 0 (71 files); mypy strict 0
(16 files); actionlint 0; **381 passed**, branch coverage 79%;
`pip-audit` 0; `uv build` 0; Python 3.14.10 wheel venv full suite + CLI
smoke pass; Bun 1.4.5 bridge fixtures 6/6; paired-eval dry run 0 with AC-14
EXPERIMENTAL. Same-host targeted A/B: no material runtime regression.

Qualifications: deterministic verification **QUALIFIED**; live
compatibility **PARTIAL**; empirical readiness **BLOCKED_BY_ENVIRONMENT**
(superseded by the execution-gate closure: configured and dry-run validated,
but isolation is unvalidated); demonstrated token efficiency **NONE**
(AC-14 EXPERIMENTAL).

## Empirical pilot readiness (2026-12-09, directive baseline `ffb0c53`)

E01–E04 closed locally; full audit trail in `STABILIZATION_LEDGER.md`.

- `benchmarks/pilot.toml` is authoritative and validated by
  `eval_paired.py --pilot`: harness version pin, explicit model, task ids,
  trials, seed, stop rules, budgets and artifact destination. Live flags
  that conflict with it are rejected, and an unavailable harness/model
  refuses execution instead of substituting.
- Hard limits (per-run timeout, trial count, wall clock between runs) are
  distinguished from the soft observed-token threshold; no strict provider
  token cap is claimed.
- Records are fsynced incrementally; interruption keeps completed evidence;
  loss of required accounting stops the schedule.
- Both arms share the objective and the independent oracle. ASEP is
  appended only to the treatment prompt and installed only in that arm.
  Whole-system pairs and per-mechanism evidence are reported separately,
  and the four-task pilot is explicitly `scope="pilot"`.
- Mechanism evidence distinguishes invocation, delivered context,
  transformation, original retention, recovery invocation and exact
  recovery. A nonempty bundle or an existing snapshot is not success.
- Token semantics require the documented harness version plus exercised
  subset relationships; `missing`/`partial`/`measured`/`estimated` usage
  stay distinct; configuration equivalence uses observed installation
  evidence; isolation remains **UNKNOWN**.
- Gates: **408 passed**, branch coverage 79%, ruff/format clean, mypy
  strict clean (16 files), `pip-audit` clean, `uv build` ok.
- Offline pilot dry run and the machine-readable readiness report
  (`benchmarks/results/pilot-readiness.json`) pass. **No live calls were
  authorized or made**; AC-14 remains **EXPERIMENTAL**.

## Execution gate closure (2026-12-09, directive baseline `716baa7`)

F01–F03. Focused tests were run against the baseline first: of the new F01/F02
tests, **6 failed / 4 passed** (blocked isolation, failed offline validation
and ad-hoc live gating; unexercised semantics in a pilot; contradicted
semantics; aggregate/stop policy consistency). After the fixes all pass and
the full suite is green. No live model request was made or authorized.

- **F01** reporting and execution now share one readiness policy
  (`_pilot_readiness_now`, `_live_gate`). Live execution refuses when the
  execution environment is unvalidated, when mandatory offline validation
  fails, or when the harness/model capability check fails; explicit
  authorization (`ASEP_LIVE_EVAL=1`) is required independently of readiness.
  The gate covers both the pilot schedule and the ad-hoc live path, and a
  blocked run never invokes the model runner.
- **F02** stop rules and aggregate qualification now share one policy:
  contradicted subset semantics stop the schedule; consistent but unexercised
  semantics are tolerated only inside the bounded pilot, stay UNKNOWN and can
  never qualify; missing/partial usage still stops as unavailable accounting;
  cache-write semantics remain UNKNOWN. A legitimate zero-valued subset is not
  a contradiction.
- **F03** this status document, the stabilization ledger, the capability
  matrix and `benchmarks/pilot.toml` now state the evidenced state instead of
  the earlier readiness claim.

Evidenced state, kept distinct:

| Aspect | State |
|---|---|
| Deterministic implementation | **verified** (428 tests, strict gates) |
| Pilot configuration and schedule | **configured/validated** (12 pairs / 24 runs, offline dry run passed) |
| Execution environment | **BLOCKED** (isolation unvalidated; bubblewrap available but not approved, used or validated) |
| Live measurements | **unavailable** (not authorized, no isolated live run) |
| AC-14 | **EXPERIMENTAL** |

Final gates: locked sync 0; ruff check/format 0 (72 files); mypy strict 0
(16 files); **428 passed**, branch coverage 79%; `pip-audit` 0; `uv build` 0.
Readiness report: `pilot_state=BLOCKED_BY_ENVIRONMENT`, `readiness=blocked`,
stages `configuration=validated`, `harness=verified`, `model=listed`,
`execution_environment=unverified`, `dry_run=passed`,
`authorized_pilot=blocked`, `empirical_qualification=not-qualified`;
blockers `isolation_unvalidated`, `live_evaluation_not_authorized`;
qualification gaps `token_semantics_unverified`,
`usage_accounting_unverified`, `pilot_scale_sample`,
`native_arm_host_exposure`.

## Execution isolation integration (2026-12-09, baseline `399c3bb`)

Operator approved bubblewrap (`bwrap 0.13.1`) and selected
`opencode/subq-savant-1.4-free` as the pilot model. The evaluation runner now
executes every live harness invocation inside a bubblewrap sandbox and refuses
to execute without it.

Harmless offline probes run through the *same* invocation as live runs and
validate the actual guarantees: host home and host `/tmp` hidden (the
authoritative oracle fixtures live outside the sandbox), host mounts
read-only, workspace writable, environment allowlisted (no host credentials
inherited; `ASEP_EVAL_PASSTHROUGH_ENV` is the explicit operator exception), pid
namespace isolated, and the pinned harness executes. `used`/`validated` are
derived from those probes, never hardcoded; readiness fails closed when
bubblewrap is unavailable.

Network egress remains **shared**: bubblewrap alone cannot filter it and no
egress proxy is approved. This is recorded as a limitation, not claimed as
isolation.

- 10 focused tests in `tests/test_sandbox_isolation.py`; the first run was
  **9 RED / 1 passed** (the fail-closed no-bubblewrap case already held).
- Model pin changed to `opencode/subq-savant-1.4-free` (listed by the
  harness; successful request still unverified, substitution still refused).
- Gates: locked sync 0; ruff check 0; format 0 (73 files); mypy strict 0
  (16 files); **438 passed**, branch coverage 79%; `pip-audit` 0; `uv build` 0.
- Readiness report: `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `readiness=ready-not-authorized`; stages configuration validated, harness
  verified, model listed, execution environment verified, dry run passed,
  authorized pilot ready, empirical qualification not-qualified; only
  blocker `live_evaluation_not_authorized`.
- AC-14 remains **EXPERIMENTAL**.

## Final execution acceptance (2026-12-09, baseline `4a604d2`)

The ad-hoc live path now uses the same mandatory runtime acceptance as the
configured pilot. Runtime evidence carries the policy signature it was
collected under, so missing, failed, skipped, empty or stale evidence blocks
execution. Explicit model authorization (`ASEP_LIVE_EVAL=1`) and shared-network
acceptance (`ASEP_ACCEPT_SHARED_NETWORK=1`) remain independent operator
actions.

Runtime evidence is classified without conflation: the offline bridge fixture
and actual OpenCode plugin loading are verified; a model-driven callback is
**UNKNOWN** until the authorized pilot. No mock harness is counted.

- Focused RED→GREEN: ad-hoc runtime failure, stale signature, evidence
  identity, classification, and the documented live command.
- Gates: locked sync 0; ruff check/format 0 (74 files); mypy strict 0
  (16 files); **460 collected, all passed**; `pip-audit` 0; `uv build` 0.
- Readiness report: `READY_FOR_AUTHORIZED_PILOT`, runtime validated, only
  blocker `live_evaluation_not_authorized`.
- Live command:
  `ASEP_LIVE_EVAL=1 ASEP_ACCEPT_SHARED_NETWORK=1 uv run python benchmarks/eval_paired.py --pilot benchmarks/pilot.toml`
- AC-14 remains **EXPERIMENTAL**.

## Handoff acceptance closure (2026-12-10, baseline `0347061`)

The mandatory runtime probe set is explicit and enforced. Runtime evidence
must carry the signature of the effective environment policy; plain,
incomplete, skipped or stale evidence is rejected before execution. The
signature includes explicitly permitted passthrough variable names, never
their values, so credentials remain confidential.

- Focused RED→GREEN: incomplete probe set and passthrough signature binding.
  Unidentified and incomplete signed evidence are rejected at the acceptance
  boundary.
- Baseline remote CI: GitHub Actions `verify` run `48356865347`, success.
  Uncommitted changes are not covered by that result.
- Gates: locked sync 0; ruff check/format 0 (74 files); mypy strict 0
  (16 files); **464 collected, all passed**; `pip-audit` 0; `uv build` 0.
- Fresh readiness report: `READY_FOR_AUTHORIZED_PILOT`, runtime validated
  (8/8), model-driven callback UNKNOWN, only blocker
  `live_evaluation_not_authorized`.
- No authorization was present: no live request was made and no pilot record
  was produced.
- AC-14 remains **EXPERIMENTAL**.

## Token accounting correction (2026-12-10, baseline `a98cf5a`)

The authorized pilot stopped after one accepted ASEP run because the adapter
treated OpenCode's exclusive token components as subsets and discarded
`cache.write`. The exact event breakdown is not recoverable; only the
8,293-token aggregate and three measured events were preserved, and nothing
was reconstructed from the aggregate.

The adapter now maps `input` as non-cached prompt, `output` as visible output,
and carries cache read, cache write and reasoning as separate components. The
event total is their sum. The core `UsageEvent` contract is unchanged.

- Source: OpenCode v2.4.5 `session/usage.ts` and `schema/token-usage.ts`.
- `record()` may context-size prompt components when `contextTokens` exists;
  `step_finish` does not expose it, so context occupancy versus consumption
  remains UNKNOWN.
- Future records persist a sanitized numeric breakdown, malformed usage count,
  exact semantics detail and an explicit diagnosis state.
- Gates: locked sync 0; ruff check/format 0 (74 files); mypy strict 0
  (16 files); **469 collected, all passed**; `pip-audit` 0; `uv build` 0.
- Historical pilot artifacts were not modified. No new live request was made.
- AC-14 remains **EXPERIMENTAL**.

## Request interception transition (2026-12-10, baseline `a98cf5a`)

The approved architecture now records two interception surfaces: the existing
tool interceptor and an optional, explicitly configured local request
interceptor for OpenAI-compatible Chat Completions (`ARCHITECTURE.md` §7.4).
The request surface reuses the existing core; it is not a model router,
credential manager, replacement harness, provider fallback system, mandatory
daemon or general-purpose proxy.

Implementation: `src/asep/interceptor.py` (ASGI/HTTP adapter),
`src/asep/core/interception.py` (pure classification, protected-information
policy, integrity verification), `src/asep/core/measurement.py`
(capability-aware measurement classes), `asep intercept` CLI.

Functional acceptance (fixture, mock upstream; no live model call):

| ID | Status | Evidence |
|---|---|---|
| F-I01 | PASS (fixture) | fixed upstream; status/streaming preserved; unrelated paths rejected; no redirects or retries |
| F-I02 | PASS | protected roles/fields/tool identity compared; independent integrity check before send |
| F-I03 | PASS | reduced tool output recovered byte-exactly from the retained blob |
| F-I04 | PASS | deterministic filter decisions; no model call |
| F-I05 | PASS | unknown/malformed/small/unsupported/uncertain input preserved byte-for-byte |
| F-I06 | PASS | credentials forwarded opaquely; measurement records contain no header values |
| F-I07 | PASS | existing adapters untouched; shared idempotence marker prevents double transformation |

Local efficiency: exact request/response byte counts and documented bytes/4
estimates are recorded; transformation overhead is part of the existing net
benefit gate; no transform when savings are not positive. These are local
estimates, not savings evidence.

- Gates: locked sync 0; ruff check/format 0 (79 files); mypy strict 0
  (19 source files); **498 collected, all passed**; `pip-audit` 0
  (`asep` is local-only); `uv build` 0; offline runner estimates only.
- Live harness compatibility is UNKNOWN: no harness configuration was changed
  and no live request was authorized.
- AC-14 remains **EXPERIMENTAL**. Provider usage observed by the interceptor
  is not verified complete task-level consumption.
- Historical pilot artifacts were not modified. No commit or push.

## Request interception hardening (2026-12-10, baseline `8a13ed4`)

Material defects in the new interception boundary were closed without
reopening core stabilization. Each confirmed defect was reproduced before the
fix and covered by a regression test; synthetic local upstream fixtures only,
no live model request.

| Item | Status | What changed / evidence |
|---|---|---|
| I01 agent-accessible recovery | PASS (fixture) | Reduction now requires explicit `--recovery-surface {mcp,cli}`. A synthetic probe is retained and recovered byte-exactly through the same workspace boundary before any transform; every reduced tool message is re-recovered and compared before exposure. Unknown/failed recovery preserves the original. No HTTP blob-retrieval endpoint was added |
| I02 authorization and retention | PASS | Loopback-only binds (non-loopback rejected), explicit upstream, workspace-bound retention, `--optimize` requires workspace + recovery surface, sensitive-output bypass preserved. Client/workspace/retention boundaries documented in `ARCHITECTURE.md` §7.4 and `CAPABILITY_MATRIX.md` |
| I03 measurement privacy | PASS | Arbitrary provider usage objects are no longer retained; only named numeric components, subset flags, diagnosis and provenance are persisted. Correlation IDs accept a bounded safe charset only, otherwise a generated ID is used. Records contain no headers, prompts or tool text |
| I04 streaming correctness | PASS | Streams are classified `complete`, `incomplete`, `upstream_error`, `client_cancelled` or `client_disconnected`. A terminal signal (`[DONE]` or `finish_reason`) is required for `complete`; interrupted streams keep partial byte counts and are never complete. Upstream close is verified on disconnect |
| I05 provider usage integrity | PASS | Negative/non-integer quantities are rejected as malformed; total/component and subset contradictions are detected; unknown semantics never combine components; missing components stay `None`. Contradictory data never yields a total |
| I06 interception overhead | PASS | Latency is split into classification, optimization+retention, upstream response, streaming duration and total lifecycle. Timing starts before body parsing/optimization, so total includes optimization work |
| I07 HTTP resource/protocol handling | PASS | End-to-end headers preserve multiplicity; framing headers are re-derived (content-length only for buffered bodies); buffered responses are bounded during read; streaming uses a configured idle timeout; upstream cleanup is verified on normal, error, cancellation and pre-iteration paths. Single upstream, no redirects/retries/ambient proxy preserved |

F-I01–F-I07 evidence now includes the hardening tests above:
`tests/test_interceptor.py` (I01, I02, I03, I04, I06, I07) and
`tests/test_core_interception.py` (I03, I05).

- Gates: locked sync 0; ruff check/format 0 (79 files); mypy strict 0
  (19 source files); **521 collected, all passed**, branch coverage 83%;
  `pip-audit` 0; `uv build` 0.
- Installed-distribution verification: wheel installed in an isolated venv;
  `asep intercept --help` 0; loopback smoke through the installed CLI against
  a local mock upstream relayed the response, preserved duplicate headers,
  forwarded the authorization header, and wrote a private measurement record
  with normalized provider usage and latency buckets.
- Verified runtime capabilities: non-streaming and SSE relay, stream outcome
  classification, bounded request/response observation, disconnect
  cancellation and cleanup, provider usage normalization/integrity,
  workspace recovery probe and exact post-transform recovery, latency
  buckets, duplicate header preservation.
- Unsupported configurations (rejected): non-loopback bind; upstream with
  embedded credentials, query or fragment; `--optimize` without workspace or
  recovery surface; unknown recovery surface; multiple upstreams or other
  API protocols.
- Remaining compatibility limitations: harness endpoint support is required
  and not auto-configured; the harness's actual access to the recovery
  surface is an operator assertion (only the ASEP side is probed); HTTP
  clients are per-request; provider-reported usage is not verified
  task-level consumption; live harness integration is UNKNOWN.
- AC-14 remains **EXPERIMENTAL**. No live model request, no global harness
  configuration change, no commit or push.

## Interceptor integration acceptance (H01–H04, 2026-12-10)

Baseline `32261c9`. Core stabilization was not reopened. Evidence is from a
synthetic local upstream and the installed harness; no live provider request
was made.

| Item | Status | Evidence |
|---|---|---|
| H01 actual recovery surface | PASS | Boundary probe now invokes the declared surface's real interface: `asep recover`/`asep status` as a CLI subprocess (exact bytes plus workspace identity) or the MCP stdio server through the official client. Unknown/failed surfaces preserve the original. `tests/test_interceptor.py` covers both surfaces, an unsupported surface, and MCP workspace binding |
| H02 streaming failure semantics | PASS | Upstream interruption and clean-but-unterminated EOF abort the downstream response instead of completing it; client cancellation/disconnect is classified separately; partial bytes and outcomes are recorded. Verified with a real TCP client in `tests/test_interceptor_http.py` and against the installed server (client observed `RemoteProtocolError`, 53 partial bytes, record `upstream_error`) |
| H03 consistent resource bounds | PASS | Streaming-request error envelopes now use the same bounded reader as every other buffered path. Real-TCP tests verify the bound and that the upstream connection is closed during body processing. Loopback-only, single upstream, no redirect/retry/ambient proxy are unchanged |
| H04 accounting bound to capabilities | PASS | Upstream usage semantics default to UNKNOWN; inclusive/exclusive normalization is applied only with version-specific evidence. Explicit provider totals stay `provider_supplied` (never replaced by a derived total), missing stays unavailable, and contradictions never become a total. `tests/test_core_interception.py`, `tests/test_interceptor.py` |

### Actual harness integration

Installed harness: **OpenCode 2.5.1** (`opencode v2.5.1`; the mission text
names v2.4.5, but that is not the installed binary). Project-scoped
`opencode.json` only, deterministic synthetic upstream, no global
configuration change.

Observed over four intercepted requests:

1. The harness's real Chat Completions request reached the interceptor.
2. Observation-only mode forwarded it unchanged and the harness rendered the
   synthetic completion.
3. With `--optimize --recovery-surface mcp`, the eligible `shell` tool result
   was reduced (`optimized_messages=1`, `asep-filtered:` marker, 44,384 -> 40,832 bytes).
4. The harness invoked the declared MCP tool
   `asep_recover {"ref":"blob:00c159f7..."}`; the returned result was
   `status=ok` for the same ref and contained the exact original pytest output.
5. Protected system and user messages were byte-identical across all three
   main requests (SHA-256 prefixes `93a4032d3846c258` / `791d44843a476365`),
   as was the assistant tool-call message.
6. The already-reduced tool message is never transformed twice (shared
   idempotence marker; `tests/test_interceptor.py`).
7. Usage records keep provenance: provider endpoint, upstream request id,
   `diagnosis=unverified_semantics`, `cached_subset_of_input=null`,
   `reasoning_subset_of_output=null`, `total_provenance=provider_supplied`.

This establishes harness interoperability with a synthetic upstream, not
live provider compatibility or empirical token savings.

### Verification

- Local gates: locked sync 0; ruff check/format 0 (80 files); mypy strict 0
  (19 source files); **532 collected, all passed**, branch coverage 83%;
  `pip-audit` 0; `uv build` 0.
- Installed distribution (isolated venv from the built wheel):
  `asep 1.0.0`; `asep intercept --help` 0; the same OpenCode integration above
  ran against the installed `asep` binary and the ASEP MCP server from that
  installation.
- Installed-server real-client stream smoke: interruption is observable
  downstream; oversized streaming error envelope returns bounded
  `502 upstream_response_too_large`; client disconnect closes the upstream
  connection.
- Remote: GitHub Actions `verify` for the baseline `32261c9` is green. The
  changes in this section are not committed or pushed, so no remote CI covers
  them yet.

Verdict: **READY_FOR_AUTHORIZED_PROVIDER_VALIDATION**. AC-14 remains
**EXPERIMENTAL**.

## Provider validation and interceptor evaluation (2026-12-10)

Baseline `c9129f0`. Production core and interceptor were frozen; this work adds
an interceptor-specific evaluation mode and evidence. No external model request
was made. Historical `benchmarks/pilot.toml` and its results are unchanged.

| Item | Status | Evidence |
|---|---|---|
| Provider capability | PROVISIONALLY COMPATIBLE, AUTH UNVERIFIED | `opencode/subq-savant-1.4-free` is listed by OpenCode 2.5.1. The native runtime uses `/v1/responses`; an explicit model-level package override to `@opencode/ai/providers/openai-compatible` makes the harness use `/v1/chat/completions`, which the interceptor serves. Catalog auth is `OPENCODE_API_KEY` plus OpenCode Console sign-in; no OpenCode credential is stored on this host |
| Minimal provider smoke | NOT RUN (no authorization) | Procedure and exact configuration in `PROVIDER_VALIDATION.md`; requires a new explicit authorization and a credential |
| Interceptor matched pilot | CONFIGURED, OFFLINE-VERIFIED | `benchmarks/interceptor-pilot.toml`: observation-only vs optimized interceptor, same provider/model/harness/recovery exposure/workload/isolation/accounting, no independent tool plugin, 9 matched pairs / 18 runs |
| Evaluator adaptation | IMPLEMENTED | `benchmarks/eval_paired.py` loads `[interceptor]`, launches the interceptor per arm, attributes records to the run, preserves explicit/missing/failed usage, keeps optimization time, and reports request-boundary provenance separately from harness usage |
| Measurement provenance | REQUEST-BOUNDARY ONLY | `interceptor_experiment.measurement` records requests, optimized messages, provider totals, missing usage, failed requests, optimization ms, request ids and stream outcomes; `verified_task_level_consumption=false`, hidden retries not claimed |
| OpenCode 2.5.1 token semantics | VERSION-SPECIFIC OFFLINE EVIDENCE | Synthetic provider prompt=100/cached=40, completion=20/reasoning=5, total=120 produced `step_finish` input=60, output=15, cache.read=40, cache.write=0, reasoning=5. Registry keeps v2.4.5 history and marks v2.5.1 from this local probe, not a live request |

### Offline verification evidence

- `--dry-run --pilot benchmarks/interceptor-pilot.toml`: passes,
  `configuration_equivalent=ok`, `ac14=EXPERIMENTAL`.
- `--readiness-report --pilot benchmarks/interceptor-pilot.toml`:
  `READY_FOR_AUTHORIZED_PILOT`, harness `opencode v2.5.1` verified, model
  listed with request success unverified, runtime probes all passed including
  offline interceptor arm separation, sole blocker `live_evaluation_not_authorized`.
- Installed OpenCode 2.5.1 + installed ASEP wheel + synthetic upstream, using
  the real selected model id and the Chat Completions package override:
  observation-only relay returned the synthetic completion; optimized mode
  reduced an eligible `shell` tool result, the harness invoked `asep_recover`
  through MCP, and the exact original came back. Protected messages were
  unchanged.
- `tests/test_interceptor_eval.py` covers config loading, arm-config
  separation observed on disk and in records, request attribution, missing and
  failed usage, stop conditions, and version-specific token semantics.

### Verification

- Local: locked sync 0; ruff check/format 0; mypy strict 0 (19 source files);
  **538 collected, all passed**; `pip-audit` 0; `uv build` 0.
- Remote: GitHub Actions `verify` for the pushed baseline `c9129f0` is the last
  remote evidence; these changes are not committed or pushed.

Verdict: **READY_FOR_AUTHORIZED_PROVIDER_SMOKE**. AC-14 remains
**EXPERIMENTAL**.
