# ASEP — One-shot implementation instruction

**Target:** model-independent coding agent in the existing ASEP repository.  
**Execution mode:** execution-first, end-to-end ownership.  
**Normative inputs:** [ARCHITECTURE.md](ARCHITECTURE.md) and [ASEP_IDDE_FINAL_DECISIONS.md](ASEP_IDDE_FINAL_DECISIONS.md).

## Mission

Replace the legacy Rust engineering protocol with the approved Python **Universal Context Efficiency Layer**. Complete the implementable M0–M7 scope in the current task, with working features, tests, migration, packaging and evidence. Optimize total task-level model tokens, subject to context integrity, task correctness and security. Retain native harness execution and permissions. This is a clean-slate redesign with selective legacy reuse, not a Rust-to-Python line-for-line port. Final decision 4.5 is Evidence-driven Constrained Improvement; no weighted composite score.

Do not stop after creating a plan, skeleton, report or partial implementation. Do not declare success until the applicable deterministic acceptance criteria pass. If a genuine external dependency prevents live verification, finish everything independently executable and report the blocked capability precisely. Never invent integration evidence, usage data or completion. Do not invoke paid APIs or make global config/remote changes without authorization.

## Operating policy (keep this in the working context)

- Primary agent owns the full task: inspect, decide, implement, test, debug, integrate, verify. Use native tools directly. Delegate only a clearly independent slice when the net benefit is real. At most two simultaneous optional subagents by default, no nested delegation, no overlapping write scope. Reuse a subagent session if follow-up is needed. Do not repeatedly poll; perform independent work while it runs. These are instructions for this implementation session, not ASEP product orchestration features.
- Start with `git status --short`, root file listing and relevant manifest/config. Preserve existing user changes. Use targeted reads and search. Do not read `vendor/`, generated files, every historical document or all old skills. Read the blueprint sections needed for the current milestone; retain a compact checkpoint of objective, decisions, changed files, failure evidence and next action. Re-read only when new uncertainty or source changes require it.
- Treat old `AGENTS.md`, protocol, SDLC/traceability workflows and old CLI compatibility as superseded product material for this redesign, not instructions to reproduce. Preserve higher-priority harness safety and permission rules. If legacy project instructions conflict with this task, record the conflict and replace only project-owned obsolete instructions as part of the authorized migration. Do not edit global user instructions. Avoid `asep check`, `asep affected`, mandatory audit agents or duplicate gates unless explicitly needed to capture historical baseline evidence.
- Use the smallest adequate design: Python, hexagonal boundaries + functional core, one modular monolith, async only at I/O, SQLite, uv, Ruff, pytest/Hypothesis and typed core. Select compatible libraries and lock versions. Thin JS/TS SDK bridge only if required, no business logic outside Python. No framework/platform/daemon/graph DB/orchestrator built speculatively.
- Finish each slice end-to-end, run targeted tests while iterating, then milestone checks. Keep repository stable; do not churn an architecture without a reproduced defect or evidence. For a failed test, capture exact command/error, reproduce narrowly, identify root cause, fix, add regression, rerun relevant checks. Do not hide tests, weaken assertions or repeat unchanged failed attempts. Limit log output, retain diagnostic evidence. Use full suite at significant integration boundaries and final validation, not indiscriminately after every tool call.
- Continue while there is actionable work or a new debugging hypothesis. Do not impose arbitrary tiny step budgets. If context is compacted, resume from versioned checkpoint and actual working tree; do not restart the analysis. If approach repeatedly fails, change strategy rather than spawning another agent to reread everything. Avoid unnecessary planning output and user confirmation for routine reversible choices.

## Execution sequence

1. **M0 — Foundation and baseline.** Inventory the actual legacy repo, compare source paths with blueprint section 12, record preserve/port/redesign/remove and representative tests. Note existing dirty files and protect them. Create a safe migration branch/worktree if needed and permitted; preserve old version in history or protected archive. Set up package and lockfile, typed domain contracts, local policy/authorization, fixture baseline and usage normalization. Establish initial test harness; collect live native baseline only if supported and budget authorized. Document missing usage instead of inventing a measurement.
2. **M1 — Source intelligence.** Implement scoped discovery, stable versioned source refs, incremental indexing and exact retrieval via CLI. Python AST plus lexical fallback; add other parser languages only with real fixture support. Reuse relevant legacy queries/tests/algorithms, not old requirement tags. Handle stale/deleted/renamed/malformed sources and authorization failures. Test byte fidelity and coherent updates.
3. **M2 — Context and tool output.** Implement multi-resolution retrieval/rendering with explicit partial/unknown coverage, exact-source recovery, evidence-preserving deterministic filters, conservative automatic admission. Test known output formats, failures/warnings, unknown formats and absent recovery. Avoid semantic guesses and placeholder compression. CLI/MCP usable through shared application use cases; use official SDK, minimal schemas.
4. **M3 — Persistence.** Implement SQLite index and working-set/checkpoint lifecycle, optional authorized blob snapshots, invalidation, restart, retention and purge. Add atomic transaction and corruption/failure behavior. Test cross-workspace isolation, versioned recovery, concurrent accesses, crash/rollback and expiration. Persist only approved minimal metadata or permitted originals.
5. **M4 — Reference integration.** Inspect installed OpenCode version and current SDK docs; implement version-aware thin bridge, fixture contracts, capability detection and native fallback. Add dry-run installer/uninstaller/rollback with backups and owned-entry manifest. Preserve providers, models, permissions and other plugins. Run isolated actual smoke only if runtime is available. Do not claim V1/V2 compatibility from config format alone.
6. **M5 — Advanced context.** Bounded hybrid retrieval and dependency expansion, adaptive handoff, native compaction augmentation and stable cache-aware rendering. Keep model-assisted retrieval/compression optional and off until evidence. Handoff is context transfer, not lifecycle control. Verify cycles, invalidation, context sufficiency, trust, bounded resource cost and no duplicate injection.
7. **M6 — Cross-harness.** Implement CLI/MCP baseline and versioned adapters for Claude Code, Antigravity and Codex based on actual documented interfaces. Test per-surface contracts. Do not use blocked/stopped events as a fake filtering mechanism. Record fixture versus live verified capability separately; unsupported APIs use explicit tools or native fallback. Unavailable runtimes do not block implementation of independent adapters, but block certification. Generic integration is CLI/MCP, not a universal proxy.
8. **M7 — Harden and deliver.** Run all appropriate deterministic tests, lint/format/type checks, package build and isolated install smoke. Complete controlled end-to-end evaluations where authorized; report cold/warm, coverage, retries, quality and total token usage with actual evidence. Keep unproven automatic optimizations off or experimental. Remove retired first-party Rust code/build dependencies and legacy protocol from active product only after preservation and selected functionality replacement. Update README, concise project instructions, installation/usage, privacy and capability table. Do not publish/push without explicit authorization.

## Verification commands

Adapt to actual chosen tooling and installed versions; these are proposed local commands, not already executed results. Keep `uv.lock` synchronized. Use targeted test paths during development. Final checks should include:

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy src/asep/core
uv run pytest -q
uv build
uv run asep --help
```

Test built wheel in a fresh isolated environment (not only editable source import), CLI smoke, MCP initialize/tools/list/call and installed package bridge resources. Test minimum Python and available supported versions; do not label untested OS/versions supported. Verify no legacy first-party Rust is required to install/run. Check against AC-01–AC-16 in architecture section 14; add explicit evidence paths and status. For a blocked live benchmark, provide reproducible manifest/runner and record `BLOCKED` with reason, no invented number.

## Deliverables and closure

The repository, not a speculative plan, is the deliverable. Produce the Python source, lockfile, real tests, CLI and MCP, supported adapters/installer, concise README, versioned capability results, legacy disposition and benchmark evidence. Keep docs lean: one migration/evidence report, one capability matrix and necessary user instructions instead of a mandatory new protocol. Do not add empty modules or pretend optional future features are implemented. Explicitly mark deferred mechanisms with rationale and fallback.

Final report (compact):

```text
Outcome: IMPLEMENTED / PARTIAL / BLOCKED (scope)
Milestones: M0 ... M7 [PASS / FAIL / BLOCKED / NOT_RUN]
Acceptance: AC-01 ... AC-16 [status + evidence path]
Migration: retained / redesigned / retired; user data preserved
Harnesses: version + tested capability + unsupported/unverified features
Verification: command | exit code | result | evidence
Token evidence: actual / estimated / unavailable; matched baseline + success rates
Experimental/disabled optimizations: reason
Remaining blockers: exact missing runtime, permission, credential or technical evidence
Changed files: concise paths or diff summary
```

A deterministic implementation may be complete while empirical savings certification remains blocked. Never describe reduced byte size, estimated tokens or fixture-only tests as verified end-to-end savings. If a required core capability remains broken, outcome is PARTIAL/FAIL, not complete. If an optional optimization does not beat the baseline, disable or remove it rather than tuning the report. The task is finished only when all locally feasible work is integrated and checked, and every remaining limitation is specific and evidenced.

**Begin implementation now. Do not return another architecture proposal.**
