# ASEP — Final IDDE Decision Baseline

**Status:** Design decisions approved; conceptual audit closed; implementation and empirical validation pending.

**Decision count:** 35 across four phases. **Audit closure:** 18 accepted resolutions.

## 1. Product direction

ASEP is an adaptive, model-independent and harness-independent context efficiency layer. Its sole primary optimization objective is to minimize total token consumption required to complete a task, subject to context integrity, task correctness, and security constraints.

Software engineering is the initial application domain; the core information model is general-purpose. ASEP augments native harnesses rather than replacing their execution ownership, orchestration, or permission systems. OpenCode, Claude Code, Antigravity, Codex, and other harnesses are supported according to verified capabilities, not assumed feature parity.

The old engineering protocol is not a compatibility obligation. Reuse is selective. All first-party business logic is migrated to Python; thin native-language bridges are allowed only where integration requires them.

## 2. Approved decisions

### Phase I — Foundation (7/7)

| ID | Final decision | Binding interpretation |
|---|---|---|
| 1.1 | C — Adaptive Harness Extension | Combine transparent augmentation and explicit tools according to native capabilities. |
| 1.2 | C — Software Engineering First, General-purpose Core | Prioritize coding workloads without constraining the information model to code. |
| 1.3 | C — Adaptive | Shared core and capability-aware adapters. |
| 1.4 | C — Unified Context Model | Represent heterogeneous context without requiring indiscriminate acquisition. |
| 1.5 | C — Recoverable Context Reduction | Reduced views retain authorized access to authoritative originals; lossy views are not authoritative. |
| 1.6 | C — Adaptive Automatic | Optimize automatically only when capability, authorization, risk, and benefit permit. |
| 1.7 | C — Constrained Task-level Efficiency | Optimize end-to-end token consumption subject to integrity and correctness constraints. |

### Phase II — Architecture & Context Engine (9/9)

| ID | Final decision | Binding interpretation |
|---|---|---|
| 2.1 | B — Hexagonal + Functional Core | Modular monolith; pure core policies and calculations separated from infrastructure. Ports only at real boundaries. |
| 2.2 | B — Hybrid Sync–Async | Synchronous functional core; asynchronous I/O where useful; bounded concurrency and profiling-led parallelism. |
| 2.3 | B — Adaptive Incremental Indexing | Process changes incrementally; validate freshness and fall back to original sources. |
| 2.4 | B — Embedded Hybrid Storage | SQLite for metadata/indexes, source references and optional content-addressed snapshots. No mandatory external database. |
| 2.5 | B — Adaptive Hybrid Retrieval | Prefer lexical and structural methods, expand through dependencies, use semantic methods only when justified. |
| 2.6 | B — Adaptive Multi-resolution Context | Reference, signature, structural view, exact excerpt, and full-fidelity source as appropriate. |
| 2.7 | B — Versioned Persistent Working Set | Versioned checkpoints, context cache, invalidation, recovery, and workspace isolation. |
| 2.8 | B — Deterministic-first Adaptive Intelligence | Conventional algorithms by default; optional AI must demonstrate net benefit and respect authorization. |
| 2.9 | B — Pragmatic Typed Python | uv, Ruff, pytest, Hypothesis; typed core; mature dependencies selected by actual needs. |

### Phase III — Harness Augmentation (10/10)

| ID | Final decision | Binding interpretation |
|---|---|---|
| 3.1 | B — Native-first Adaptive Integration | Native hooks/plugins when supported; MCP and CLI as available fallbacks. No mandatory provider proxy. |
| 3.2 | B — Python Core + Thin Native Bridges | All business logic in Python. Non-Python bridge code is limited to required integration transport/lifecycle. |
| 3.3 | B — Adaptive Evidence-preserving Filtering | Preserve execution status, material diagnostic evidence, and authorized recovery of original output. |
| 3.4 | B — Adaptive Minimal Tool Surface | Small goal-oriented tools with bounded schemas and progressive discovery/batching where supported. |
| 3.5 | B — Cache-aware Context Optimization | Consider prefix stability and actual provider behavior; freshness overrides cache reuse. |
| 3.6 | B — Native Compaction Augmentation | Support native compaction with checkpoints and recoverable references; do not replace it by default. |
| 3.7 | B — Adaptive Context Handoff | Transfer scoped context without taking over delegation, scheduling, or ownership. |
| 3.8 | B — Adaptive Deterministic Offloading | Offload suitable operations to conventional algorithms without assuming authority over semantic decisions. |
| 3.9 | B — Adaptive Local Runtime | Stateless execution or persistent local process where justified; bounded lifetimes and native fallback. |
| 3.10 | B — Capability-tiered Support | Enable only verified capabilities; lower tiers remain usable. |

### Phase IV — Assurance & Delivery (9/9)

| ID | Final decision | Binding interpretation |
|---|---|---|
| 4.1 | B — Risk-based Integrity Assurance | Validate source identity, provenance, freshness, recoverability, constraints, and context sufficiency according to risk. |
| 4.2 | B — Local-first Governed Processing | Local default, workspace isolation, governed retention, explicit authorization for external processing. |
| 4.3 | B — Risk-aware Graceful Degradation | Fall back for optimization failures only within native security boundaries; deny unauthorized operations. |
| 4.4 | B — Controlled End-to-end Evaluation | Compare native harness and native harness + ASEP under comparable task/model/configuration conditions. |
| 4.5 | B — Evidence-driven Constrained Improvement | **Final audit closure option C** supersedes the initial Phase IV option C (Weighted Composite Score). The original Phase IV option label for this chosen policy was B. No weighted aggregate acceptance score. |
| 4.6 | B — Clean-slate with Selective Reuse | Rewrite architecture; preserve useful algorithms, tests and evidence selectively; no legacy product compatibility obligation. |
| 4.7 | B — Value-driven Vertical Delivery | Ship testable end-to-end slices according to measured value. |
| 4.8 | B — Unified Python Distribution | Single Python distribution with CLI, MCP and harness-specific installation lifecycle. |
| 4.9 | B — Evidence-driven Capability Evolution | Admit new capabilities only when concrete need, benefit, boundaries, and removal path are established. |

## 3. Final optimization acceptance policy (4.5)

A candidate optimization is eligible only if:

1. Context integrity and authorized recoverability are maintained; relevant context sufficiency is evaluated, not inferred from recoverability alone.
2. Task correctness is maintained, with no material quality regression on comparable workloads and with all required correctness checks passing.
3. Security, privacy, and native permissions are not weakened.
4. Total task-level token consumption is demonstrably reduced against the applicable native baseline, accounting for all optimization overhead and retries.
5. Secondary resource costs remain acceptable for the intended workload.

Latency, CPU, RAM, storage, maintainability and monetary cost are reported separately and used to diagnose or compare eligible alternatives. They cannot compensate for violating hard constraints or justify a token regression as an accepted token optimization. Thresholds, practical effect sizes, and measurement tolerances are to be specified from baseline evidence before evaluating candidates.

Account for primary, subagent, compaction, optional model-based retrieval and compression, and failed attempts. Count each provider-reported token once: cached input is a subset of input when reported that way; reasoning is not added again when included in output. Separate measured usage from estimated or unavailable usage. Report completion/success rates and include the cost of failed attempts. Do not equate byte reduction, cache hits, or reduced individual request size with verified end-to-end token savings.

## 4. Accepted cross-phase audit resolutions

| Audit | Accepted resolution |
|---|---|
| 01 — Objective alignment | Adopt Evidence-driven Constrained Improvement; supersede Weighted Composite Score. |
| 02 — Product identity | Limit ASEP to information/context optimization, not orchestration. |
| 03 — Architecture | Avoid speculative ports and abstraction layers. |
| 04 — Python migration | Thin native bridges only where required. |
| 05 — Concurrency | Keep core synchronous and async at suitable I/O boundaries. |
| 06 — Information model | Demand-driven acquisition, not collect-everything. |
| 07 — Indexing | Validate source versions and invalidate stale records. |
| 08 — Retrieval | Adaptive expansion and exact-source fallback when context may be insufficient. |
| 09 — Compression | Preserve provenance and authorized recovery; summaries are not authoritative. |
| 10 — Persistence | Isolate workspaces and enforce retention. |
| 11 — AI processing | Deterministic-first; evaluate net token benefit. |
| 12 — Tool optimization | Evidence-preserving transformation and access to originals when permitted. |
| 13 — Prompt caching | Freshness overrides cache hit rate. |
| 14 — Delegation | Native harness retains execution/lifecycle ownership. |
| 15 — Reliability | Gracefully degrade optimization; fail closed at security boundaries. |
| 16 — Interoperability | Negotiate capabilities based on verified runtime behavior. |
| 17 — Evaluation | Controlled end-to-end evaluation, including correctness and failure costs. |
| 18 — Evolution | Require evidence before introducing new complexity. |

Acceptance of an audit resolution is design-level closure, not a claim of implemented or tested conformance.

## 5. Consolidated global invariants

- **INV-01:** Minimum total token consumption is the primary optimization objective.
- **INV-02:** Context integrity, task correctness and security cannot be traded away.
- **INV-03:** Context reduction must be recoverable within authorized access and retention boundaries; unavailable originals must be disclosed, not represented as recoverable.
- **INV-04:** Acquire and expose information only as needed.
- **INV-05:** Preserve authoritative source identity, provenance and freshness.
- **INV-06:** Business logic remains independent of harness and model.
- **INV-07:** The native harness retains execution ownership.
- **INV-08:** Prefer deterministic processing over additional model inference.
- **INV-09:** Count the full cost of optimization end-to-end.
- **INV-10:** Optimization failure must not break otherwise authorized native execution or weaken security.
- **INV-11:** Enable integration capabilities only when supported and authorized.
- **INV-12:** New complexity requires demonstrable benefit.

## 6. Architecture baseline

```text
Native harnesses (OpenCode / Claude Code / Antigravity / Codex / others)
                 |
      Capability-aware adapters
      (hooks / plugins / MCP / CLI)
                 |
      Python application use cases
                 |
           Functional core
       - Information intelligence
       - Context engine
       - Context lifecycle
       - Execution optimization
       - Optimization evaluation
                 |
       Infrastructure adapters
       (SQLite / filesystem / parsers / optional AI)
```

The five core capability groups are logical boundaries in a modular monolith, not separate services. The functional core contains deterministic policies and transformations; I/O, persistence, transport, and optional inference run through actual integration boundaries.

Initial technology direction: Python, uv, Ruff, pytest, Hypothesis, SQLite, suitable source parsers, native integrations, unified Python packaging. Avoid mandatory daemons, custom orchestration, mandatory SDLC, custom provider gateways, external graph/vector database services by default, and speculative public plugin infrastructure.

## 7. Proposed delivery sequence retained from the audit

| Milestone | Scope |
|---|---|
| M0 | Baseline, measurement contracts, Python foundation. |
| M1 | Source intelligence, incremental indexing, exact retrieval. |
| M2 | Multi-resolution context and evidence-preserving tool output. |
| M3 | Persistent context, checkpoints, invalidation and recovery. |
| M4 | Reference harness integration and native lifecycle. |
| M5 | Adaptive retrieval, handoff and cache-aware optimization. |
| M6 | Cross-harness integration and verified capabilities. |
| M7 | Controlled evaluation, security hardening, packaging and release. |

OpenCode is the proposed reference integration, not a permanent support priority or a claim of verified compatibility. Each milestone must deliver a testable vertical capability; disable or defer an optimization when evidence does not justify it.

## 8. Implementation details still open

The following are implementation selections, not unclosed IDDE architecture decisions: minimum Python version; type checker; parser/MCP libraries; concrete schemas and interfaces; storage/retention defaults; resource budgets; benchmark tasks, sample sizes and acceptance margins; verified per-version adapter capability matrix; legacy component disposition after source inventory; exact packaging/install mechanics.

Resolve these with the approved invariants and the simplest evidence-supported choice. Reopen an approved decision explicitly only if evidence reveals a material conflict or infeasibility. No legacy compatibility obligation does not authorize accidental changes to user data or unrelated harness configuration.

## 9. Closure

All 35 IDDE decisions and 18 conceptual audit resolutions are approved. This baseline is ready to be compiled into a detailed architecture blueprint and implementation instructions. No implementation, runtime compatibility, or actual token savings is certified by this document. No source code or harness configuration is modified by this closure.
