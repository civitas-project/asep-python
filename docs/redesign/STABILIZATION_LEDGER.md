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
