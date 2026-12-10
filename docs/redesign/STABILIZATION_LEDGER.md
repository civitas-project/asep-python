# ASEP stabilization ledger

Directive: audit/stabilize/qualify baseline
`636a701edf64b8a70c11f92fb820fe8be41a7bd4`. Statuses: `PENDING` |
`CONFIRMED` | `DISPROVEN` | `RESOLVED` | `BLOCKED`. Every entry:
`ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence`.

## Phase 0 baseline (recorded 2026-12-08, pre-change)

- Revision: `636a701` (clean tree). CPython 3.12.16 in venv (system 3.14.8),
  uv 0.13.9, Linux x86_64.
- `uv sync --locked` → 0; `uv run ruff check .` → 0;
  `uv run ruff format --check .` → 0 (46 files);
  `uv run mypy --strict src/asep/core` → 0 (6 files);
  `uv run mypy --strict src/asep` → 4 errors (16 files);
  `uv run pytest -q` → 158 passed.
- Historical PASS claims treated as unverified until Phase 1–4 probes.

## Ledger

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| A06 | Critical | RESOLVED | Live reads followed parent symlinks (`is_symlink()` final-only, resolve-check→read TOCTOU); installer writes check-then-write | `test_a06_*` (7 tests incl. installer) | dirfd/O_NOFOLLOW contained reads (`read_contained_bytes`, fd-walk discovery) + contained installer read/write/unlink; symlink component → denied | RED→GREEN in `tests/test_stabilization.py`; full suite green |
| A07 | Critical | RESOLVED | Digest-only blob recovery; stored ref never compared; unknown ref + valid digest returned bytes | `test_a07_*` | `blob_refs` associations (schema v2, backfilled); source recovery requires (digest,ref) association + expiry + policy recheck; identical content keeps per-identity rows | `test_a07_cross_source_digest_refused`, `test_a07_unknown_ref_with_valid_digest_refused`, `test_a07_identical_content_*`; migration test `test_storage_v1_to_v2_migration` |
| A08 | High | RESOLVED | Checkpoint text injected bare into additionalContext/injectSteps/event.system (ARCH §3 elevation) | `test_a08_*` | `checkpoint_text()` frames content as untrusted data at the single choke point; Claude/Codex keep documented additionalContext surface; Antigravity injectSteps and OpenCode session-system hook disabled (system channels only) | `test_a08_checkpoint_text_framed_as_untrusted_data`, hooks tests updated; bridge session hook removed |
| A09 | High | RESOLVED | Handoff included full checkpoint regardless of recipient scope; sufficiency inherited from unscoped bundle; unknown diagnostics unscoped | `test_a09_*` | Checkpoint included only for whole-workspace recipients (else omitted + noted); path-bearing unknown entries filtered; sufficiency recomputed after scope filtering | `test_a09_handoff_excludes_out_of_scope_checkpoint`, `test_a09_handoff_sufficiency_recomputed_after_scope_filter` |
| A01 | High | RESOLVED | `sufficiency_for` ignored expansion truncation, rank drops, missed mandatory materialization | `test_a01_*` | Downgrade SUFFICIENT→PARTIAL on rank-limit drops, expansion truncation, or denied/unavailable anchor/symbol materialization | `test_a01_expansion_truncated_not_sufficient`, `test_a02_rank_limit_drops_explicit` |
| A02 | High | RESOLVED | `ranked[:max_candidates]` silent; `ExpansionResult.truncated` unread | `test_a02_*` | Dropped candidates emitted as `OmittedRef(reason="rank-limit")`; truncation emitted as `expansion-truncated:` unknown entry | `test_a02_rank_limit_drops_explicit` |
| A03 | High | RESOLVED | Item cost = body+16; headers/omitted/unknown uncounted; used understated emitted surface | `test_a03_*` + stateful invariant | Item cost = rendered header+body estimate; `used_estimate_tokens` = fixed-point estimate of complete rendered surface (text and JSON, A15); over-budget metadata downgrades sufficiency | `test_a03_used_estimate_matches_rendered_surface`; Hypothesis ContextCompilation caught+fixed fixed-point/sufficiency interaction |
| A04 | High | RESOLVED | Content-regex classification ignored command identity; prose→pytest, mixed prose+porcelain transformed dropping prose, traceback frames dropped | `test_a04_*` | Command corroboration (contradicting command passes through); commandless requires validated structure (pytest banner/FAILED::, compiler density, pure porcelain); traceback frames/File lines/failure headers preserved | `test_a04_prose_with_pytest_numbers_passes_through`, `test_a04_pytest_with_command_transforms_and_keeps_traceback`, git/compiler cases |
| A05 | Medium | RESOLVED | Ambiguity/cycles already handled (unique-only). Residual: unique bare-name cross-file resolution without import evidence | `test_a05_*` counterevidence + hardening | Resolution requires dotted-exact, same-file, or import-of-target-module evidence; otherwise surfaced `unresolved-call:` | `test_a05_cross_file_unique_without_import_unresolved`, `test_a05_cross_file_with_import_resolves`, `test_a05_same_file_chain_resolves` |
| A12 | Medium | RESOLVED | Benefit gate used char length, ignored recovery-wrapper cost | `test_a12_*` | Gate: estimated(transformed)+wrapper_reserve < estimated(original); wrapper text single-sourced in core | `test_a12_net_loss_after_wrapper_rejected` (tuned +14-token case), `test_a12_any_transform_must_be_net_positive` |
| A13 | Medium | RESOLVED | Snapshot persisted before transform decision (pass-through outputs retained); retention failure raised | `test_a13_*` | Decide-first (pure), retain only on transform, expose reduced output only after successful retention; retention failure → native pass-through | `test_a13_pass_through_not_snapshotted`, `test_a13_snapshot_failure_passes_through_native` |
| A14 | Low | DISPROVEN | AUTO→L3 alleged defect. It is the ARCH §5 initial policy; small-original L4 escalation and high-risk floor exist; no in-repo evidence justifies another mapping (evidence-driven policy) | `test_a14_auto_resolves_l3_and_high_risk_floor` (counterevidence) | none | counterevidence test green on baseline and after |
| IDX-1 | High | RESOLVED | Index reuse ignored `parser_version` | `test_idx_parser_version_invalidation` | Reuse requires current expected parser version; stat shortcut likewise | RED (parsed=0)→GREEN |
| IDX-2 | High | RESOLVED | Incomplete discovery treated as deletion; unreadable dir crashed discovery (unguarded `is_file()`) | `test_idx_unreadable_dir_incomplete_not_removed` | `DiscoveryResult.complete`; removals withheld + diagnostic when incomplete; fd-walk errors are diagnostics, never crashes | RED (PermissionError)→GREEN |
| IDX-3 | High | RESOLVED | Production publish had no reverify (test hook only); concurrent index() could publish stale generations silently | `test_idx_production_reverify_on_concurrent_edit`, `test_idx_concurrent_publish_stale_base_refused` | Always reverify changed sources pre-publish; `base_generation` optimistic check in `publish_index` with bounded retry | RED→GREEN |
| IDX-4 | Medium | RESOLVED | Signature heuristic counted brackets in strings/comments; multiline signatures truncated. Non-ASCII spans were already exact (counterevidence) | `test_idx_signature_multiline_bracket_in_string`, `test_idx_unicode_spans_exact` | tokenize-based header-colon location with heuristic fallback | RED→GREEN; unicode guard green throughout |
| A10 | Medium | RESOLVED | `build_context` re-indexed (walk+read+hash all files) per request | `test_a10_warm_reindex_skips_body_rereads`, `test_a10_mtime_preserved_edit_detected` | Stat-key shortcut (ino,size,mtime_ns,ctime_ns persisted schema v2); ctime catches mtime-forged edits without full reads | pyperf (120 files): index_warm 110.6→79.9 ms, context_anchor 274.9→128.3 ms |
| A11 | Medium | RESOLVED | Lexical retrieval O(repo) substring scans | `test_a11_fts_lexical_retrieval_and_update` | SQLite FTS5 (`file_fts`, transactional with publish; delete/update coherent); hits re-verified by exact count on contained bytes; scan fallback when FTS5 unavailable | pyperf context_lexical 324.5→140.7 ms; update/delete coherence test green |
| A15 | Medium | RESOLVED | Budget accounted text surface only; MCP JSON surface could exceed | stateful invariant | `used` = max(text, JSON) estimates in same fixed point | `tests/test_stateful.py::test_context_compilation_stateful` invariant |
| MUT | Medium | RESOLVED | Targeted mutation testing (authorization/sufficiency/admission cores) | mutmut 3.10, `only_mutate` information/context/optimization | configured in pyproject `[tool.mutmut]`; branch tests added from survivor triage (`tests/test_information_branches.py`) | Run 1 (905 mutants): 495 killed, 410 survived (concentrated in filter internals). `information.py` survivors 73→13 after branch tests + 2 reruns; remaining 13 inspected as equivalent (redundant literal/encoding-case mutants). Optimization/context survivors remain recorded, not gated |
| P5 | High | BLOCKED | AC-14 empirical qualification: no authorization for multi-trial live evaluation in this directive; pilot n=1 inconclusive (native 11,789 vs ASEP 11,896) | `benchmarks/eval_paired.py` (dry-run validated) | Paired harness implemented (5 task families, oracles, ARCH §11 metric); live guard `ASEP_LIVE_EVAL=1` | `tests/test_eval_harness.py`; dry-run exit 0; optimizations remain experimental/off |

## Phase 3 infrastructure verification

| Tool | State | Evidence |
|---|---|---|
| pytest-cov (branch) | configured + run | `[tool.coverage]` in pyproject; TOTAL 76% (core 92–97%, application 87%); cli/mcp/__main__ 0% in-process (subprocess surfaces; see ledger note) |
| Hypothesis | extended | `tests/test_stateful.py`: 3 state machines vs reference models (source/recovery/context lifecycles) |
| Import Linter | equivalent existing test | `tests/test_import_boundary.py` AST scan demonstrably enforces the AC-01 core boundary (all non-core asep modules + SDK/IO forbidden in core); no separate dep added per directive allowance |
| pip-audit | run | `uv run pip-audit` → no known vulnerabilities (asep itself not on PyPI: expected skip) |
| mutmut | targeted, see MUT row | `only_mutate` core trio; exhaustive runs explicitly avoided |
| pyperf | run | `benchmarks/bench_runtime.py`; baseline vs after in `benchmarks/results/` (gitignored) and numbers in A10/A11 rows |
| GitHub Actions | configured | `.github/workflows/verify.yml` (3.12 + 3.14 matrix; YAML validated locally; not run on GitHub from here) |
| mypy strict | extended | `uv run mypy --strict src/asep` → 0 (16 files; was core-only, 4 baseline errors fixed) |

## Notes

- Probes that produced the original CONFIRMED verdicts ran pre-fix from
  `/tmp/opencode/probe_stab.py`, `probe2.py`, `probe3.py` (session
  evidence); durable regressions live in `tests/test_stabilization.py`
  (RED before fixes, GREEN after).
- Legacy tests adjusted only where fixtures encoded pre-directive
  behavior, with assertion strength preserved: git fixture 300→600 files
  (net-benefit gate), context budget 30→60 (honest A03 costs), Antigravity
  hook expectation {} (A08), bridge session-hook removal coverage.
- No commit/push performed (not authorized by this directive).

## Residual directive addendum (2026-12-09, baseline `0901b01`)

Sequential B01–B09. Every row: regression test written first (RED),
root-cause fix, GREEN verification. No commit/push (not authorized).

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| B01 | High | RESOLVED (local) | CI run 48106294291: Bun missing (bridge tests failed, never reached audit/build/smoke); `.python-version` 3.12 forced both matrix jobs | workflow inspection + local bridge run | pinned `oven-sh/setup-bun` 1.4.5 before tests; `UV_PYTHON` + `uv sync --python ${{matrix}}`; in-env version assert inside uv env and smoke venv; per-interpreter cache key; checkout@v5/setup-uv@v6/cache@v4; dedicated bridge step (never skipped) | YAML parsed locally; bridge suite 6/6 under bun 1.4.5; 3.14.10 wheel-venv full suite passes. **Remote CI not claimed**: no push/run authorized in this directive |
| B02 | High | RESOLVED | SUFFICIENT despite ambiguous anchors, unresolved mandatory deps, incomplete discovery, hop-limit truncation, missed mandatory materialization, query-only retrieval (probe: all six cases returned SUFFICIENT) | `test_residual_b02_b03.py` B02 tests (RED pre-fix) | `IndexReport.complete` preserved into build_context; ambiguous anchors reported `ambiguous-anchor:` and never resolved; `sufficiency_for(complete=...)` gate (coverage requires complete discovery, no ambiguity/truncation/unresolved deps/material misses/rank drops, anchors present); `expand_dependencies` marks hop-limit frontier truncation; denied/unavailable for any ranked candidate and mandatory `no-match:` count as missed materialization; query-only capped at PARTIAL | B02 tests GREEN; probe rerun: all cases PARTIAL; stateful query-only invariant |
| B03 | High | RESOLVED | Budget downgraded sufficiency but returned oversized bundles (used 75 > budget 5) | `test_residual_b03_*` budget tests | `admit_items(overhead=...)` reserves fixed mandatory metadata; iterative enforcement on the actual rendered surfaces (text+JSON fixed point): drop lowest-ranked optional items deterministically until the bundle fits; mandatory evidence that cannot fit yields BLOCKED + `budget-unsatisfiable` unknown + omitted reason (never silent oversize, never estimated-as-measured tokens) | tiny-budget/UTF-8/mandatory tests GREEN; Hypothesis invariant: used<=budget or explicit unsatisfiable |
| B04 | High | RESOLVED | FTS5 unicode61 prefix search missed interior substrings (`xotic`→∅), silent 500 cap hid candidates, empty FTS returned no fallback | `test_residual_b04.py` differential suite | trigram FTS (`tokenize='trigram case_sensitive 0'`, Python-side `lower()` folding incl. Unicode); candidate semantics = full-query OR token substring (Unicode tokens split on `_`/punctuation) proven against exhaustive reference; short terms (<3) or incomplete coverage → explicit scan fallback (`None`), never truncation (limit removed); legacy unicode61 tables migrated in place preserving bodies; index-time backfill of missing rows; publish/rollback/delete coherence preserved | 13-query differential vs reference GREEN; 600-file no-cap test; wipe→fallback→backfill; legacy migration; rollback coherence |
| B05 | High | RESOLVED | Expiry lived on the per-digest `blobs` row: retaining identical bytes under source B renewed expired source A's recovery | `test_residual_b05.py` | schema v3: `blob_refs.expires_at` per (digest, ref_id) association; `put_blob` renews only its own association (legacy row keeps max expiry for reporting); per-association expiry in `_associated_blob`; direct `blob:` recovery expired iff no valid association; purge deletes expired associations and unlinks shared bytes only when orphaned; v2→v3 backfill from legacy row, v1→v2→v3 chain verified; concurrent retain/purge thread test | association-specific expiry, repeated-retention, purge-count, migration, concurrency tests GREEN |
| B06 | High | RESOLVED (bounded guarantee) | SQLite connect, blob write/read/unlink, and `clear_all` were path-based: symlinked `.asep`/db/`-wal`/blob dirs silently redirected state outside the workspace | `test_residual_b06.py` (state-dir symlink RED pre-fix) | threat model documented in `storage.py` docstring (planted-symlink adversary guaranteed; active concurrent mutator + above-anchor identity explicitly out of model; POSIX dir_fd/O_NOFOLLOW required, fail-closed); dirfd-walk verification of state tree + db/sidecar `lstat`-nofollow checks before connect + `PRAGMA database_list` resolved-path recheck; blob temp-write/`os.replace`/read/unlink dirfd-relative with digest verification; fd-recursive `clear_all`; fd-based installer plugin-dir rmdir | 8 adversarial tests GREEN (symlinked state/db/-wal/blob-subdir/blob-file, clear_all descent, uninstall rmdir); existing symlink suites GREEN |
| B07 | High | RESOLVED (harness); AC-14 stays EXPERIMENTAL | `evaluate_eligibility(integrity_ok=True, security_ok=True, secondary_ok=True)` constants; missing token fields coerced to 0; cache read double-counted (subset flags false); duplicate events undeduped; oracle `exec()` in controller; mislabeled/grep-only tasks; fixed arm order; positive point estimate qualifiable | `test_residual_b07.py` (16 tests) + updated `test_eval_harness.py` | tri-state evidence-derived predicates (ok/violated/unknown; missing evidence ⇒ EXPERIMENTAL, never PASS); parser: missing/malformed totals ⇒ unavailable (missing), validated AI-SDK subset semantics (cache/reasoning/cache-write subsets, no double count), provider part-id dedup; runs record env fingerprint (model/harness/python/platform/config hash/seed), fixture hash, matched pairs, usage completeness incl. timeout-partial streams; seeded balanced arm order; representative workloads (explore decoy fixture, real bug repair, interacting multi-file implementation, failure investigation, recovery requiring blob retrieval) with isolated subprocess pytest oracles (no `exec`); AC-14 blockers enumerated, DEMONSTRATED only with zero blockers | dry-run report: ac14 EXPERIMENTAL, blockers [synthetic_data, pilot_scale_sample, missing_hard_constraint_evidence]; gate passes only on complete synthetic records in tests (logic proof, not an empirical claim); **no live run performed** (not authorized) |
| B08 | Medium | RESOLVED | Dependency expansion seeded only explicit anchors; query-matched symbols never seeded traversal. Additional defect found: relations loop reported `unresolved-call:` even for graph-resolved edges | `test_residual_b08.py` | query-matched symbols seed expansion (deduped with anchors, same evidence-based graph/bounds/truncation surfacing); relations loop consults the graph (edge to matching target = resolved, no false unknown) | query-seeded same-file/cross-file-import expansion GREEN; hop-limit truncation visible; ambiguity preserved; clean anchor chain now correctly SUFFICIENT |
| B09 | High | RESOLVED | Handoff scoped only items; unknown entries filtered by string prefix leaked out-of-scope symbol names and externally-originating diagnostics; checkpoint taken from latest task regardless; checkpoint frame delimiters breakable by content; Claude/Codex SessionStart injected framed text with no established authority boundary | `test_residual_b09.py` | provenance-based diagnostic scoping from snapshot relations/symbols (path entries by relpath; unresolved-call kept iff caller in scope AND target not out-of-scope-only; anchor entries by in-scope definitions; unestablishable ⇒ omitted); scoped `omitted` metadata in handoff output/text; `checkpoint_text(task_id)` task isolation + frame-delimiter neutralization in all fields; SessionStart injection disabled on Claude/Codex (OpenCode/Antigravity already disabled) via hooks + installer CAPABILITIES + matrix downgrades | 8 B09 tests GREEN; hooks/installer/handoff suites GREEN with updated expectations |

### Verification hardening (§12) and final gates (§13), actuals

- Hypothesis: ContextCompilation gained budget-enforcement and
  query-only-never-sufficient invariants; RecoveryLifecycle gained
  direct-`blob:` consistency vs association expiry. Differential
  retrieval (B04) and migration/retention invariants (B05) added.
- Subprocess CLI/MCP coverage: suites already exercise both via real
  subprocesses; in-process branch coverage for `cli.py`/`mcp_server.py`/
  `__main__.py` remains 0%. Process-startup coverage plumbing was judged
  impractical/fragile for this suite and was not added (documented
  residual, not hidden).
- Targeted mutmut on changed critical behavior
  (`admit_items`, `sufficiency_for`, `expand_dependencies`; 92 mutants):
  **89 killed**. Three equivalent survivors, justified: expand tail
  check `and`→`or` (frontier empty ⇒ loop body no-op in both forms) and
  two `graph.get(node, …)` default mutants (frontier nodes are
  guaranteed graph keys, default unreachable). Earlier core-trio
  survivors (filter internals, `information.py` equivalents) remain as
  recorded in the MUT row above.
- Gates: `uv sync --locked` → 0; `ruff check .` → 0; `ruff format
  --check .` → 0 (60 files); `mypy --strict src/asep` → 0 (16 files);
  `pytest --cov=asep --cov-branch` → **320 passed**, coverage 78%
  (core 94–97%); `pip-audit` → 0 (clean; asep not on PyPI expected skip);
  `uv build` → 0; wheel-from-sdist build → 0; Python 3.14.10 installed
  wheel venv: full suite + CLI smoke pass; Bun bridge fixtures 6/6
  (bun 1.4.5); paired-eval dry-run exit 0 with AC-14 EXPERIMENTAL.
- pyperf (120-file fixture, `benchmarks/results/bench-b09-candidate.json`,
  environment metadata embedded): index_cold 445 ms, index_warm 58.2 ms,
  context_lexical 137 ms (±33 ms variance; short-token queries take the
  explicit scan fallback), context_anchor 122 ms — vs post-stabilization
  559 / 79.9 / 140.7 / 128.3 ms. (An early candidate showed warm-index
  regression from a redundant snapshot in FTS backfill; profiling found
  it and the fast path above removed it.)
- Remote CI: **not run** — B01 workflow is fixed and locally validated,
  but no push was authorized, so no PASS is claimed for run 48106294291's
  successors.

### Revised acceptance and qualifications

- AC-01–AC-10, AC-12, AC-13, AC-15, AC-16: **PASS** (B07 hardened AC-13
  accounting; B02/B03 harden AC-04).
- AC-11: **PASS(fixture) / BLOCKED(live)** — Claude/Codex `add_context`
  downgraded to disabled (B09); OpenCode scoped live evidence unchanged;
  Antigravity/Codex/Claude live probes remain unavailable here.
- AC-14: **EXPERIMENTAL** — harness no longer manufactures qualification;
  no authorized multi-trial live evaluation exists.
- Deterministic correctness qualification: **QUALIFIED** (320 tests,
  strict gates, targeted mutation triaged; residuals: subprocess-surface
  in-process coverage 0%, prior filter-internal mutation survivors).
- Live harness compatibility qualification: **PARTIAL**.
- Empirical token-efficiency qualification: **NOT QUALIFIED**.
- Not production-ready while live-harness and AC-14 blockers remain.
  No commit/push performed (not authorized by this directive).

## Final correctness closure addendum (2026-12-09, baseline `2e51f84`)

Sequential C01–C06. The new regression suite was also run against a clean
worktree at `2e51f84` to record RED evidence: **25 failed / 5 passed** of 30
tests (`test_residual_c01.py`, `c02`, `c03`, `c04`, `c05_c06`). After the
fixes all 30 pass, and the full suite is green (below). No commit/push.

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| C01 | High | RESOLVED (local) | Remote run `48204814445` died before jobs: workflow-level `env` referenced `matrix.python-version`, which is unavailable there | `actionlint` (RED: 2 errors on line 12) + `test_residual_c01.py` | moved `UV_PYTHON` into `jobs.verify.env`; Bun pin, explicit matrix interpreter, in-env version asserts and the never-skipped bridge step preserved | `actionlint` → 0; workflow regression test GREEN; remote CI **not claimed** until both matrix jobs actually pass on GitHub |
| C02 | High | RESOLVED | Anchor dependencies were optional; dedup could discard a mandatory candidate; span merge applied one file-wide mandatory flag; unknown truncation could erase `budget-unsatisfiable` | `test_residual_c02.py` (5 tests, 4 RED at baseline) | `Candidate.mandatory`; direct dependencies of explicit anchors are required (deeper hops stay optional, query seeds never confer mandatory status); dedup upgrades instead of dropping; mandatory tracked per merged span; `_cap_unknown` prioritizes budget diagnostics | budget pressure on anchor+dependency → PARTIAL/`budget-unsatisfiable`; two-hop drop stays SUFFICIENT; dedup and span-merge tests GREEN |
| C03 | High | RESOLVED | Backfill trusted live bytes without comparing the snapshot digest, wrote without generation/identity binding, and counted coverage by row count; coverage was marked complete even when reads failed | `test_residual_c03.py` (9 tests; 7 RED at baseline) | new `fts_coverage(ref_id, version_digest, generation)` maintained transactionally with `file_fts`; backfill accepts only digest-verified bodies and publishes under `BEGIN IMMEDIATE` with expected generation + per-source version recheck; search requires coverage by identity/version/generation and a real FTS row, else scan fallback; bodies use the same `errors="replace"` decoding as the reference scan | migration, stale worker, stale version, unavailable source, rollback, restart, FTS availability transition, non-UTF8 differential tests GREEN |
| C04 | High | RESOLVED | An existing content-addressed blob was reused without verifying its bytes; purge unlinked files before committing, so a failed transaction restored associations without data; no directory fsync ordered file entry before DB commit; GC could race a concurrent retain | `test_residual_c04.py` (3 tests; 2 RED at baseline) | `_ensure_blob_bytes` verifies an existing blob and explicitly repairs corruption from the bytes in hand, fsyncs the subdirectory; `put_blob` publishes file+association under the DB write lock; purge commits retention first, then unlinks each orphan under a write-lock recheck | corrupted-blob repair, injected purge failure (association + bytes intact), controlled unlink/retain race GREEN; B05/B06 suites still GREEN |
| C05 | High | RESOLVED (oracle independence); isolation remains UNKNOWN | Oracles ran the tests sitting in the model's writable directory, and live records defaulted `isolated=True` | `test_residual_c05_c06.py` (C05 tests RED at baseline) | oracle-owned fixtures snapshotted outside the task scope before the run; unexpected modifications/deletions are an integrity failure; the oracle executes in a fresh dir with model-owned mutable files plus authoritative copies; `isolated` is `None` because subprocess+tempdir+timeout is not a sandbox | tampered-test test still fails the authoritative oracle; allowed `calc.py` edit passes with unchanged oracle identity; isolation recorded as unknown (`bwrap` exists on this host but is not used by the pipeline, so its presence proves nothing) |
| C06 | High | RESOLVED (harness); AC-14 stays EXPERIMENTAL | Pair matching only validated arrived records; interrupted streams could look complete; numeric fields were coerced; isolation/representativeness had defaults; correctness was aggregate-only; no uncertainty analysis, no proof the ASEP arm transformed anything, and no raw evidence was persisted | `test_residual_c05_c06.py` (C06 tests RED at baseline) | schedule validated against planned pairs (missing/extra/duplicate/unknown ids); strict integer token fields; `interrupted` forces incomplete; per-workload correctness separated from aggregate; deterministic paired bootstrap CI must have a positive lower bound; `optimization_exercised` is evidence from the ASEP stream; isolation never inferred; explicit per-task `representative`; env fingerprint includes cache policy; report persists raw records, schedule and token semantics | duplicate/missing/unknown/empty-fingerprint rejection, partial-usage preservation, malformed-value rejection, per-workload separation, non-significant CI blocker, optimization-evidence blocker and machine-readable evidence tests GREEN |

### Final gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (65 files); `mypy --strict src/asep` → 0 (16 files); `actionlint` → 0.
- `pytest --cov=asep --cov-branch` → **350 passed**, coverage **79%**.
- `pip-audit` → 0 (clean; `asep` itself is not on PyPI, expected skip).
- `uv build` → 0; wheel-from-sdist build → 0; wheel installed in a clean
  Python 3.14.10 venv → full suite + CLI smoke pass; Bun 1.4.5 bridge
  fixtures 6/6.
- Paired-evaluation dry run → 0, `ac14=EXPERIMENTAL`, blockers
  `[synthetic_data, pilot_scale_sample, missing_hard_constraint_evidence]`.
- pyperf regression A/B on the same loaded host (120-file fixture; load
  average ≈3): warm index 71.1 ms vs 76.7 ms baseline, anchor 116.7 vs
  112.2 ms, lexical 136.0 vs 133.5 ms; warm minimum 60.1 vs 61.8 ms.
  Within noise, no material regression. Because the host was loaded,
  absolute numbers are not used for claims; the reproducible reference
  remains `benchmarks/results/bench-b09-candidate.json`.
- Targeted mutation on `core/context.py` only (changed core file; 224
  mutants): 133 killed, 91 survived. `admit_items` mutants were all
  killed; survivors are rendering/serialization/tie-break mutants (many
  equivalent formatting-only), consistent with the previously recorded
  core residuals. No exhaustive rerun.

### Qualifications after closure

- Deterministic correctness: **QUALIFIED** (350 tests, strict gates,
  targeted mutation triaged).
- Live harness compatibility: **PARTIAL** (unchanged; live Claude and
  Antigravity probes still unavailable here).
- Empirical token efficiency: **NOT QUALIFIED** (AC-14 EXPERIMENTAL;
  isolation is UNKNOWN and no authorized live evaluation exists).
- Remote CI: **not claimed** until the pushed workflow actually passes.

## Qualification-readiness addendum (2026-12-09, directive baseline `f6d0db2`)

Sequential D01–D05. The new regression files were also run against a clean
worktree at `f6d0db2` to record RED evidence: **25 failed / 6 passed**
(D01 2/2 failed, D02 4/6, D03 5/5, D04 7/7, D05 7/7). After the fixes all
pass and the full suite is green. No commit/push.

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| D01 | High | RESOLVED | The context snapshot's generation was not passed to FTS narrowing; coverage validation and the MATCH query were separate autocommit statements; the backfill plan read generation and uncovered sources in separate calls, so each could observe a different publication | `test_residual_d01.py` (2 tests, 2 RED at baseline) | `fts_search_refs(expected_generation=...)` validates coverage and retrieves inside ONE `BEGIN` read transaction; a generation mismatch returns None (authorized exhaustive scan fallback); `fts_backfill_plan()` returns generation and uncovered sources from one snapshot; `build_context` binds narrowing to the snapshot generation | racing publication between snapshot and narrowing still surfaces the file from authorized bytes; publication between coverage check and MATCH still returns the pre-publish row; B04/C03 suites GREEN; trigram FTS retained |
| D02 | High | RESOLVED | After the retention commit, unlinks were best-effort with no durable record; blob files left by an interrupted publication were undiscoverable; the count claimed reclamation even when unlink failed | `test_residual_d02.py` (6 tests, 4 RED at baseline) | `pending_blob_deletions` queue written in the retention transaction; bounded dirfd reconciliation finds managed files with no association under the write lock; each unlink rechecks references under the lock; counts separate reclaimed (`blobs`) from `pending_blobs`; unsafe/failed cleanup stays queued | interruption + restart reclaims; repeated purge is idempotent; untracked orphan reclaimed; valid association untouched; shared bytes wait for the last association; bounded reconciliation is resumable; B05/B06/C04 suites GREEN |
| D03 | High | RESOLVED | The bootstrap resampled mean per-pair percentage savings (a secondary metric), ignored failed attempts and differing accepted counts, and singleton strata produced a zero-width interval that could declare a point estimate significant | `test_residual_d03.py` (5 tests, 5 RED at baseline) | stratified paired bootstrap of the primary objective: total attributable tokens (failed attempts included) / accepted completed tasks per arm, then relative difference; both arms of a sampled pair move together; zero accepted tasks makes a sample undefined; requires >=2 pairs per stratum; mean per-pair saving is reported as descriptive only | heterogeneous costs + differing success: mean pair saving +15% while the objective CI lower bound is <=0; incomplete usage -> unavailable; zero accepted tasks -> explicit undefined; insufficient samples and singleton strata -> no interval; no significance from a positive point estimate |
| D04 | High | RESOLVED (harness); isolation stays UNKNOWN | Timeout output was discarded when bytes; malformed/truncated lines were silently dropped; usage completeness was not tied to stream completeness; token semantics were asserted without versioned evidence; configuration equivalence and runtime capability were not recorded; isolation was implied by a subprocess | `test_residual_d04.py` (7 tests, 7 RED at baseline) | `parse_opencode_stream` keeps truncated/malformed evidence; interrupted bytes are decoded and parsed; `stream_complete` is recorded and gates `usage_complete`; `validate_token_semantics` requires a known harness version plus exercised subset fields; per-run `arm_config` and pair equivalence; runtime block records harness/python/platform and bubblewrap availability with `used=false` | bytes timeout preserves the observed event; truncated vs complete stream; partial usage unavailable but non-zero; unversioned or violating semantics rejected; unverified semantics blocks coverage and AC-14; configuration mismatch recorded; bwrap 0.13.1 present but not claimed as isolation |
| D05 | High | RESOLVED (evaluation); AC-14 stays EXPERIMENTAL | Optimization evidence was one boolean requiring every ASEP run to transform output; a correct bypass, unavailability, failure and unknown evidence were indistinguishable; one mechanism's result was generalized to the architecture | `test_residual_d05.py` (7 tests, 7 RED at baseline) | per-mechanism `optimization_evidence` states (`verified`, `bypass_intentional`, `unavailable`, `failure`, `unknown`) from recorded decisions (`ASEP_EVAL_RECORD_DECISIONS=1`, no output change on failure); context compilation recorded as its own mechanism; tasks declare targets and bypass workloads; the predicate requires each applicable task's targets to be verified, accepts bypass workloads, treats unavailable/unknown as missing evidence and only failure as violated | correct bypass is not a failure; dropping context-compilation evidence prevents generalization; unavailable is not failure; a real failure blocks; recorded bypass/transform/recovery/context decisions classify correctly |

### Final gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0 (71 files); `mypy --strict src/asep` → 0 (16 files); `actionlint` → 0 (temporary Go install, workflow unchanged since C01).
- `pytest --cov=asep --cov-branch` → **381 passed**, branch coverage **79%**.
- `pip-audit` → 0 (clean; `asep` itself is not on PyPI, expected skip).
- `uv build` → 0; wheel installed in a clean Python 3.14.10 venv → full suite + CLI smoke pass; Bun 1.4.5 bridge fixtures 6/6.
- Paired-evaluation dry run → 0, `ac14=EXPERIMENTAL`, blockers
  `[synthetic_data, pilot_scale_sample, missing_hard_constraint_evidence, uncertain_saving]`.
- Same-host targeted A/B (loaded host, medians noisy; minima shown): index warm 54.7 vs 55.8 ms, anchor 108.2 vs 113.1 ms, lexical 137.0 vs 130.9 ms baseline. No material regression; absolute numbers are not used for claims.
- Pilot configuration: `benchmarks/pilot.toml` (pinned harness v2.4.5, explicit free model, 3 trials x 4 tasks, budgets, accounting, artifacts). Live calls NOT authorized and NOT run.

### Qualifications after D closure

- Deterministic verification: **QUALIFIED** (381 tests, strict gates, targeted A/B).
- Live compatibility: **PARTIAL** (live Claude/Antigravity probes still unavailable here).
- Empirical readiness: **BLOCKED_BY_ENVIRONMENT** (superseded by the
  preflight/execution-gate closure: the pilot config is prepared and the dry
  run passes, but isolation is UNKNOWN and no live evaluation is authorized).
  Token semantics must be verified from live versioned events.
- Demonstrated token efficiency: **NONE** (AC-14 remains EXPERIMENTAL; the n=1 pilot was inconclusive).

## Empirical pilot readiness addendum (2026-12-09, directive baseline `ffb0c53`)

E01–E04. Before implementation, the new regression file
`tests/test_residual_e01_e04.py` was run against the baseline:
**27 failed / 0 passed**. After the fixes all pass and the full suite is
green. No commit/push. No live model request was made or authorized.

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| E01 | High | RESOLVED | `pilot.toml` was descriptive only: nothing loaded or enforced it; the observed-token threshold was indistinguishable from a hard cap; records were persisted only at the end; scheduling continued when accounting became unavailable | `test_residual_e01_e04.py` E01 tests (11, all RED at baseline) | `load_pilot_config` validates harness/version pin, explicit model, task ids, trials, seed, budgets, stop rules, accounting and artifact destination; live execution refuses a harness-version mismatch or an unlisted model (never substitutes); CLI flags that conflict with the config are rejected; `_execute_schedule` persists the schedule and fsyncs each record, stops on budget or stop rules, and keeps completed records across `KeyboardInterrupt` | unknown task / zero trials / unknown stop rule rejected; v9.9.9 mismatch rejected; missing model rejected with "no substitution"; limits report `strict_token_cap=false` and mark `max_total_tokens` soft; token/wall/trial exhaustion each stop; accounting-unavailable stops; interruption leaves 2 JSONL records + schedule; conflicting `--trials` exits 2; `--dry-run --pilot` validates 12 pairs / 24 runs |
| E02 | High | RESOLVED (pilot scope) | `compile-context` told both arms to run ASEP, so the native baseline required the treatment; the recovery prompt also mentioned ASEP in the shared objective; whole-system and mechanism evidence were mixed; pilot scope was implicit | E02 tests (5) | `prompt_for(task, arm)` keeps one objective and appends the ASEP availability note only to the treatment arm; native runs install nothing; `design.scope`, `qualification_scope` and `experiments.whole_system` vs `experiments.mechanism_evidence` are reported separately; `scope="pilot"` is validated | native prompt contains no "asep"; treatment prompt starts from the same objective; native workspace observes `baseline`, treatment observes `asep-plugin`, a mislabelled native arm is a mismatch; pilot report says pilot only and lists the four pilot tasks; whole-system contrast/primary metric separated from non-generalizing mechanism evidence |
| E03 | High | RESOLVED | Recovery was declared verified when the snapshot blob merely existed; context adequacy was inferred from `items > 0`; the retained original was not tied to its bytes; evidence-collection overhead was unaccounted | E03 tests (5) | `original_sha256` is recorded at retention; recovery is actually invoked (`AsepService.recover`) and must return bytes matching both the blob and the claimed original; context delivery checks recorded relpaths against independent fixture expectations and re-derives the bundle; `instrumentation_s` is recorded outside arm wall time | exact recovery verified; a still-existing blob with a wrong original digest yields `original_retained=failure` and `recovery=failure`; recovery is invoked (monkeypatched call list); a nonempty but wrong-file bundle is `context_delivery=failure`; 0.25 s instrumentation reported separately from 1.0 s arm time |
| E04 | High | RESOLVED (measurement); isolation stays UNKNOWN | Token semantics accepted any nonempty version string and one exercised subset; usage completeness was inferred from a syntactically valid stream; configuration equivalence trusted arm labels | E04 tests (6) | `TOKEN_SEMANTICS_DOC` pins the documented harness version and claims; verification requires the matching version and both subset relationships exercised; `usage_state` preserves `missing`/`partial`/`measured`/`estimated` and `usage_complete` additionally requires verified semantics; `_arm_configuration` observes the installation on disk; blocker details name the exact reason | wrong/unversioned harness rejected, reasoning subset required; all four usage states distinct; a complete stream with unverified semantics is not complete usage; label-only configuration is UNKNOWN while observed evidence is ok and a mismatch is violated; isolation remains UNKNOWN with the sandbox reason recorded |

Existing D04/D05 expectations were tightened with the new requirements
(documented harness version, exact recovery) rather than weakened; no
qualification predicate was relaxed.

### Final gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (72 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest --cov=asep --cov-branch` → **408 passed**, branch coverage **79%**.
- `pip-audit` → 0 (clean; `asep` itself is not on PyPI, expected skip).
- `uv build` → 0 (sdist + wheel).
- Pilot dry run (`--dry-run --pilot benchmarks/pilot.toml`) → 0, scope
  `pilot`, 12 planned pairs / 24 runs, `ac14=EXPERIMENTAL`.
- Readiness report (`--readiness-report --pilot ...`) → 0. At the E baseline
  this reported `readiness=ready-not-authorized`; that claim is superseded:
  the preflight correctly classifies unvalidated isolation as
  `BLOCKED_BY_ENVIRONMENT` (current state below). Harness `v2.4.5` is
  verified, model `opencode/tinsel-alpha-free` is listed, substitution is not
  allowed, and limits report `strict_token_cap=false`.
- Remaining external blockers: isolation unvalidated (bubblewrap 0.13.1
  available, not used), live evaluation not authorized, token semantics and
  complete usage unverified until representative live events, pilot-scale
  sample, host-level ASEP availability in both arms.

### Qualifications after E closure

- Deterministic verification: **QUALIFIED** (408 tests, strict gates).
- Pilot readiness: **BLOCKED_BY_ENVIRONMENT** (validated config and schedule,
  dry run passed; isolation unvalidated and live evaluation not authorized).
- Empirical qualification: unchanged **EXPERIMENTAL** (AC-14); pilot
  readiness is not empirical qualification.

## Execution gate closure addendum (2026-12-09, directive baseline `716baa7`)

F01–F03. Focused F01/F02 tests were run against the baseline before the fix:
**6 failed / 4 passed**. After the fix all pass and the full suite is green.
No live model request was made or authorized.

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| F01 | High | RESOLVED (gate); execution stays BLOCKED | The live path checked only capability problems: it never consulted the readiness decision, so an unvalidated execution environment or a failed offline validation could still reach the model runner; the ad-hoc live path had no environment or offline-validation gate at all | F01 tests (5; 3 RED at baseline) | `_offline_validation` is shared by the readiness report and `_live_gate`; `_pilot_readiness_now` is the single policy; `_live_gate` requires `ASEP_LIVE_EVAL=1` independently, refuses non-READY_FOR_AUTHORIZED_PILOT states, and applies the environment/offline-validation policy to the ad-hoc path too | unvalidated isolation, failed offline validation and the ad-hoc path each refuse without invoking the runner; a ready environment reaches the schedule; missing authorization refuses even when ready |
| F02 | High | RESOLVED (policy); AC-14 stays EXPERIMENTAL | The stop rule treated every non-`True` semantics flag as failure, so a consistent but unexercised subset stopped the pilot, while the aggregate already treated it as UNKNOWN; contradictions and unexercised states were indistinguishable | F02 tests (5; 3 RED at baseline) | `_token_semantics_stop` stops on contradictions always, stops on unexercised only outside pilot scope, and leaves missing usage as "accounting unavailable"; the report keeps unexercised as UNKNOWN and never eligible; cache-write remains UNKNOWN | zero-valued subset does not stop a bounded pilot; unexercised stops outside it; contradiction stops; missing usage stops first; the same unexercised sample yields no stop but `token_semantics=unknown`, `coverage_complete=false`, not eligible, `ac14=EXPERIMENTAL` |
| F03 | Medium | RESOLVED | IMPLEMENTATION_STATUS, the capability matrix and pilot.toml still said "READY, NOT AUTHORIZED" after the preflight had classified unvalidated isolation as blocked | documentation review against the generated readiness report | stale readiness claims replaced with the evidenced state; F01/F02 policy recorded | states separated: deterministic implementation verified, pilot configured, execution environment BLOCKED, live measurements unavailable, AC-14 EXPERIMENTAL |

### Final gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (72 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest --cov=asep --cov-branch` → **428 passed**, branch coverage **79%**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Pilot dry run → 0, scope `pilot`, 12 planned pairs / 24 runs,
  `ac14=EXPERIMENTAL`.
- Readiness report → 0, `pilot_state=BLOCKED_BY_ENVIRONMENT`,
  `readiness=blocked`; harness verified, model listed, execution environment
  unverified, dry run passed, empirical qualification not-qualified. Blockers:
  `isolation_unvalidated`, `live_evaluation_not_authorized`.

### Qualifications after F closure

- Deterministic implementation: **verified** (428 tests, strict gates).
- Pilot configuration: **configured/validated** (dry run passed).
- Execution environment: **BLOCKED** (no approved isolated environment).
- Live measurements: **unavailable** (not authorized).
- AC-14: **EXPERIMENTAL**.

## Execution isolation integration (2026-12-09, baseline `399c3bb`)

Operator approved bubblewrap and selected `opencode/subq-savant-1.4-free`.
Live harness invocations now run inside a bubblewrap sandbox; without the
facility the runner refuses (fail closed). Probes executed through the same
invocation validate host home and `/tmp` hidden, host read-only, workspace
writable, env allowlisted, pid namespace isolated and harness execution.
`used`/`validated` come from the probe results, never from availability alone.

| ID | Severity | Status | Root cause | Reproduction test | Fix | Verification evidence |
|---|---|---|---|---|---|---|
| S01 | High | RESOLVED | `run_live` executed the harness as a plain subprocess that inherited the host environment, filesystem and network; `_isolation_evidence` hardcoded `used=false, validated=false` | `tests/test_sandbox_isolation.py` (first run: 9 RED / 1 passed) | Shared `_sandbox_argv`/`_sandbox_env`; every live command is wrapped in bubblewrap with a private HOME, private `/tmp`, read-only host mounts, explicit env passthrough and pid namespace; readiness predicates derive from offline probes | Real probes pass on this host: all 7 guarantees true; live path refuses when bubblewrap is absent |

### Residual limitation

Network egress is **shared** (no approved filtering proxy; live requests need
provider access). Egress filtering would require an approved proxy; the
sandbox alone cannot provide it.

### Gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (73 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest --cov=asep --cov-branch` → **438 passed**, branch coverage **79%**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Pilot dry run → 0, scope `pilot`, 12 planned pairs / 24 runs,
  `ac14=EXPERIMENTAL`.
- Readiness report → 0, `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `readiness=ready-not-authorized`, `execution_environment=verified`,
  blocker `live_evaluation_not_authorized` only.

### Qualifications after sandbox integration

- Deterministic implementation: **verified** (438 tests, strict gates).
- Pilot configuration: **configured/validated**.
- Execution environment: **verified (bubblewrap)**; network shared.
- Live measurements: **unavailable** (not authorized).
- AC-14: **EXPERIMENTAL**.

## Sandbox integration closure (S02–S05, 2026-12-09, baseline `2baa0f0`)

| ID | Status | Root cause / scope | Fix | Regression evidence |
|---|---|---|---|---|
| S02 | RESOLVED | The test asserted a literal executable name (`/usr/bin/true`); on CI the same executable resolved as `/usr/bin/gnutrue`. Controlled fixture (`tool` → `tool-real`) reproduced the literal assertion failing | Assertions now verify executable identity with `os.path.samefile`, independent of host naming. No production change | Fixture: old assertion FAIL, identity assertion true; `tests/test_sandbox_isolation.py` passes |
| S03 | RESOLVED | `_run_pytest_oracle` executed model-modified code (and imported authoritative tests) as a plain host subprocess | Oracle runs inside the approved bubblewrap sandbox: authoritative `oracle_root` bound read-only, only mutable model files in a fresh writable dir, private HOME, env allowlist, minimal PYTHONPATH. Fails closed when isolation is unavailable | `test_pytest_oracle_runs_inside_the_sandbox` (RED: host marker visible and authoritative test writable), `test_pytest_oracle_fails_closed_without_isolation` (RED: forbidden host execution) |
| S04 | RESOLVED | `run_live` set `isolated=True` from command construction alone; validation cache was not keyed by configuration; evidence had no state distinction | `_sandbox_signature()` (bwrap binary + read-only mounts) keys the validation cache; evidence reports `state` (`validated`/`failed`/`unknown`/`unavailable`) and `complete=false` with shared network; `run_live` requires a matching validated signature and sets `isolated` only from a ready marker written after bwrap initialization | Cache-key test (RED: signature not accepted), failed-initialization test (RED: was True), unavailable case; `isolated` is False when bwrap never starts the payload |
| S05 | RESOLVED (real runtime probes) | A version probe does not prove ASEP runs inside the sandbox | `tests/test_sandbox_runtime.py` executes, inside bwrap: harness version, Python packages (`asep`, `mcp`, `pytest`), ASEP CLI (`index`, `context`, `filter-output`, `status`), exact current-version recovery (historical explicitly `stale` without a retained snapshot), and project bridge loading (`loading plugin .../.opencode/plugins/asep`) in the ASEP arm only | 4 runtime probes pass; native arm shows no ASEP plugin load |

### Validated sandbox guarantees (actual probes)

`host_home_hidden`, `host_tmp_private`, `host_read_only`,
`workspace_writable`, `credentials_allowlisted`, `pid_isolated`,
`harness_runs` → all true. Network egress remains **shared** (no approved
filtering proxy); `complete` is therefore false and no complete security
isolation is claimed.

### Remaining limitations

- Network egress is not isolated.
- Model request success is unverified (listing only); `cache.write`
  accounting is UNKNOWN; complete provider usage is unverified until live runs.
- Native arm host exposure: the project interpreter is visible to both arms.
- Pilot scale (3 trials × 4 tasks) is not qualification.

### Gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (74 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest --cov=asep --cov-branch` → **447 passed**, branch coverage **79%**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Pilot dry run → 0, scope `pilot`, 12 planned pairs / 24 runs,
  `ac14=EXPERIMENTAL`.
- Readiness report → 0, `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `readiness=ready-not-authorized`; only blocker
  `live_evaluation_not_authorized`; `execution_environment=verified`.

### Empirical readiness verdict

**READY_FOR_AUTHORIZED_PILOT** (execution environment verified; live
measurements still unauthorized and unqualified). AC-14 stays
**EXPERIMENTAL**.

## Runtime equivalence and acceptance (S06–S07, 2026-12-09, baseline `0208f27`)

| ID | Status | Root cause / scope | Fix | Regression evidence |
|---|---|---|---|---|
| S06 | RESOLVED | Smoke tests bound the repository and injected source-tree `PYTHONPATH`, a more permissive environment than live execution; the venv interpreter was resolved to the base interpreter, dropping the editable install | Smoke uses the same mounts and env policy as live; absolute interpreter paths are preserved; the interpreter root and the editable package directory are exposed read-only; runtime probes now cover real context delivery, tool filtering, exact recovery, bridge transformation and arm separation | Real probes: bridge transforms output (`asep-filtered:`) and recovery works; native arm loads no ASEP plugin; CLI/context/status pass with no repository bind |
| S07 | RESOLVED | Readiness was not bound to runtime probe success; evidence had no runtime policy in its identity; shared network required no operator acceptance | `_runtime_evidence()` probes are mandatory; `_sandbox_signature()` includes runtime/environment policy; cached validation is keyed by that signature; skipped/`None` probes are never PASS; shared network requires `ASEP_ACCEPT_SHARED_NETWORK=1` in addition to independent `ASEP_LIVE_EVAL=1` authorization | Runtime failure and skipped-probe tests block readiness (RED before the binding); cache-key test (RED); shared-network refusal then acceptance test; all 8 real probes pass on this host |

### Effective runtime validation (actual)

`harness_version`, `python_runtime`, `asep_cli`, `context_delivery`,
`tool_filter`, `recovery`, `bridge_operation`, `arm_separation` → **all
true**. Isolation `state=validated`, `complete=false` (network shared).

### Remaining isolation limitations

- Network egress is shared; an approved filtering proxy is required for a
  strict allowlist.
- Model request success is still unverified (listing only); `cache.write`
  accounting is UNKNOWN; complete provider usage is unverified until live
  runs.
- Pilot scale is not qualification.

### Gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (74 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest --cov=asep --cov-branch` → **453 passed**, branch coverage **79%**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Pilot dry run → 0, scope `pilot`, 12 planned pairs / 24 runs,
  `ac14=EXPERIMENTAL`.
- Readiness report → 0, `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `runtime=validated`; only blocker `live_evaluation_not_authorized`.

### Authorized pilot command and limits

`ASEP_LIVE_EVAL=1 ASEP_ACCEPT_SHARED_NETWORK=1 uv run python benchmarks/eval_paired.py --pilot benchmarks/pilot.toml`

Limits: 280 s per run (hard), 36 trials (hard), 7,200 s wall (hard between
runs, overshoot up to one timeout), 2,000,000 tokens (soft threshold,
overshoot by one run). Schedule: 3 trials × 4 tasks = 12 matched pairs /
24 runs, seed 20261208.

Verdict: **READY_FOR_AUTHORIZED_PILOT**. AC-14 remains **EXPERIMENTAL**.

## Final execution acceptance (2026-12-09, baseline `4a604d2`)

| ID | Status | Root cause / scope | Fix | Regression evidence |
|---|---|---|---|---|
| S08 | RESOLVED | The configured pilot enforced mandatory runtime acceptance through readiness, but the ad-hoc live path checked isolation and offline validation only. Runtime evidence also had no identity at the evidence object level, so stale results could not be distinguished, and the report conflated an offline bridge fixture with plugin loading and a model-driven callback | One `_runtime_acceptance_now()` policy is shared by the pilot readiness report and both live paths. `RuntimeEvidence` carries the policy signature it was collected under; missing, failed, skipped, empty or stale evidence blocks execution. Readiness classifies the offline bridge fixture, OpenCode plugin loading and the model-driven callback separately, with the callback explicitly UNKNOWN until an authorized pilot. `pilot.toml` now documents both required environment acceptances and the mandatory runtime stage | Ad-hoc runtime failure: RED (`model runner was invoked`), GREEN after the gate. Stale signature: RED (runner invoked), GREEN after signature binding. Evidence identity: RED (`dict` has no `signature`), GREEN after `RuntimeEvidence`. Classification: RED (`KeyError: classification`), GREEN with `model_driven_callback=unknown`. Live command: RED (missing shared-network acceptance), GREEN after the config update. Skipped probe and pilot-path runtime failure are regression guards over the same shared predicate |

### Runtime evidence classes

| Class | Evidence | State |
|---|---|---|
| Offline bridge fixture | `_runtime_bridge`: installed bridge code with a stand-in harness context | **verified** (8/8 probes on this host) |
| Actual OpenCode plugin loading | `_runtime_arm_separation`: real harness loads the ASEP plugin in the ASEP arm only | **verified** |
| Actual model-driven callback | A model turn invoking the bridge during the authorized pilot | **UNKNOWN**; no mock harness is counted |

### Gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (74 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest -q` → 0, **460 collected, all passed**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Pilot dry run → 0, scope `pilot`, 12 planned pairs / 24 runs,
  `ac14=EXPERIMENTAL`.
- Readiness report → 0, `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `runtime=validated`; classification `offline_bridge_fixture=verified`,
  `opencode_plugin_loading=verified`, `model_driven_callback=unknown`; only
  blocker `live_evaluation_not_authorized`.

### Authorized pilot command and limits

`ASEP_LIVE_EVAL=1 ASEP_ACCEPT_SHARED_NETWORK=1 uv run python benchmarks/eval_paired.py --pilot benchmarks/pilot.toml`

Limits: 280 s per run (hard), 36 trials (hard), 7,200 s wall (hard between
runs, overshoot up to one timeout), 2,000,000 tokens (soft threshold,
overshoot by one run). Schedule: 3 trials × 4 tasks = 12 matched pairs /
24 runs, seed 20261208. The command documents authorization; it does not
grant it by default, and both environment variables remain operator actions.

Verdict: **READY_FOR_AUTHORIZED_PILOT**. AC-14 remains **EXPERIMENTAL**.

## Handoff acceptance closure (2026-12-10, baseline `0347061`)

| Aspect | Confirmed discrepancy | Fix | Regression evidence |
|---|---|---|---|
| Mandatory probe set | Any nonempty dict whose values were all True passed, even when mandatory probes were absent | `REQUIRED_RUNTIME_PROBES` is explicit; `_runtime_gaps()` reports missing and unproven probes; readiness and live acceptance use it | Incomplete `{"harness_version": true}`: RED (`READY_FOR_AUTHORIZED_PILOT`), GREEN (`BLOCKED_BY_ENVIRONMENT` with `runtime_unvalidated`) |
| Evidence identity | A plain runtime dict without a policy signature was accepted | Runtime acceptance requires a signature; absent identity is rejected, and a mismatched signature is stale | Unidentified and incomplete signed evidence are rejected at the acceptance boundary |
| Passthrough identity | The signature named the passthrough control variable, not the actual permitted variable names | Signature includes the effective passthrough names | RED: permitted name absent from signature. GREEN: changing the permitted name changes the signature |
| Credential confidentiality | Passthrough values could be mistaken for policy identity | Only names enter the signature, never values | Secret values are absent from both signatures; the explicit sandbox env still contains the permitted value |

### Verification actuals

- Remote CI for the baseline commit: GitHub Actions `verify`, run
  `48356865347`, conclusion **success**. This does not cover the uncommitted
  changes in this section.
- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (74 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest -q` → 0, **464 collected, all passed**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).
- Fresh readiness report → 0: `pilot_state=READY_FOR_AUTHORIZED_PILOT`,
  `readiness=ready-not-authorized`, runtime **validated** (8/8 probes),
  classification `offline_bridge_fixture=verified`,
  `opencode_plugin_loading=verified`, `model_driven_callback=unknown`; only
  blocker `live_evaluation_not_authorized`.

### Empirical authorization

`ASEP_LIVE_EVAL` and `ASEP_ACCEPT_SHARED_NETWORK` are not set in this
environment. No live model request was made, and no pilot record was
produced. The configured pilot remains 3 trials × 4 tasks = 12 matched pairs
/ 24 runs, seed 20261208, with the existing 280 s per-run timeout, 36-trial
cap, 7,200 s wall limit and 2,000,000-token soft threshold.

Verdict: **READY_FOR_AUTHORIZED_PILOT**, blocked only by independent operator
authorization. AC-14 remains **EXPERIMENTAL**.

## Token accounting correction (2026-12-10, baseline `a98cf5a`)

### Original failure

The OpenCode adapter treated `input` and `output` as inclusive totals and marked
`cache.read` and `reasoning` as subsets of them. OpenCode v2.4.5 actually
reports exclusive components. The adapter also discarded `cache.write` (`_ =
cache_write`). An event where cache read exceeded non-cached input, or
reasoning exceeded visible output, was therefore recorded as a semantics
contradiction and made usage incomplete. The failed pilot's artifacts retain
only the 8,293-token aggregate, three measured events and the aggregate flags;
the exact event breakdown is not recoverable from the preserved report,
records or authorized shell output. It was not reconstructed from the
aggregate.

### Corrected normalization

- Prompt input = `input + cache.read + cache.write`.
- Completion output = `output + reasoning`.
- Event total = `input + output + reasoning + cache.read + cache.write`.
- The adapter maps OpenCode components to the existing core fields:
  `input_tokens=input`, `output_tokens=output`,
  `cached_input_tokens=cache.read`, `reasoning_tokens=reasoning`,
  `other_tokens=cache.write`, with both subset flags false.
- `src/asep/core/evaluation.py` is unchanged. The core still supports genuine
  subset providers, and the OpenCode adapter no longer claims subset semantics.

### Source-backed semantics

`packages/core/src/session/usage.ts` at v2.4.5 defines
`tokens()` as `input=nonCachedInputTokens`, `output=visibleOutputTokens`,
with reasoning and cache separate. `packages/schema/src/token-usage.ts`
defines `total()` as the sum of every component. The same upstream file shows
`record()` applies `contextSizedTokens()` when `usage.contextTokens` is
defined. The CLI serializes the recorded message tokens, and the
`step_finish` event does not expose `contextTokens`. Context occupancy and
billed task consumption therefore cannot be distinguished from this event
stream alone; the state remains UNKNOWN.

### Regression evidence

- Cache/reasoning/cache-write event: RED `1100`, GREEN `1490`.
- Component table: cache-heavy, reasoning-heavy, nonzero cache write and
  context-sized prompt all match the upstream component sum.
- Duplicate events: aggregate and diagnostic breakdown count the event once.
- Exclusive fields: `cache.read > input` and `reasoning > output` produce no
  violation.
- Missing and malformed fields remain unavailable or malformed, never zero.
- Each future record persists a sanitized numeric breakdown, the malformed
  usage count, the exact semantics detail and a diagnosis state
  (`verified_accounting`, `contradicted_semantics`, `malformed_usage`,
  `missing_usage`, `consistent_unverified` or `partial_usage`).

### Gates (actuals)

- `uv sync --locked` → 0; `ruff check .` → 0; `ruff format --check .` → 0
  (74 files); `mypy --strict src/asep` → 0 (16 files).
- `pytest -q` → 0, **469 collected, all passed**.
- `pip-audit` → 0; `uv build` → 0 (sdist + wheel).

### Remaining measurement limitations

- `contextTokens` is not exposed by `step_finish`, so context-sized prompt
  components remain UNKNOWN.
- Usage is step-level. Retries, continuation and auxiliary requests are counted
  only when they emit a `step_finish` event.
- `cache.write` is carried in the adapter's `other_tokens` field because the
  core contract has no dedicated field.
- The failed pilot remains historical evidence only; its original breakdown
  cannot be recovered.

A new authorized pilot is not justified for AC-14 qualification while context
sizing is unknown. It could be justified as diagnostic evidence for the
corrected adapter, but it cannot establish complete task-level consumption
from `step_finish` alone. AC-14 remains **EXPERIMENTAL**.
