# ASEP — Universal Context Efficiency Layer

**Architecture blueprint v1.0.0 — 2026-12-04**  
Status: approved product/architecture decisions; implementation specification, not implemented or benchmark-certified.  
Normative decision source: [ASEP_IDDE_FINAL_DECISIONS.md](ASEP_IDDE_FINAL_DECISIONS.md). Execution entry point: [IMPLEMENTATION.md](IMPLEMENTATION.md).

## 0. Reading and precedence

Read this introduction and the relevant milestone only; do not repeatedly inject this whole document or the historical protocol into model context. The final IDDE baseline controls product decisions. This blueprint elaborates them; implementation instructions control delivery, not product direction. Actual runtime schemas and security permissions constrain integration. If a genuine conflict is discovered, record evidence, disable the affected optimization, and preserve native behavior. Do not silently change an approved decision. `4.5` is **Evidence-driven Constrained Improvement**, not Weighted Composite Score.

Keywords MUST, SHOULD and MAY express normative requirements, preferred defaults and optional choices. This is a product specification, not a new mandatory SDLC for ASEP users. Numeric defaults below are initial implementation policies, not empirical optima. There is no backward compatibility obligation to the Rust product.

## 1. Product contract

ASEP is an adaptive extension to existing agentic harnesses. Its sole primary optimization objective is minimizing total model token consumption per correctly completed task, including failed attempts and ASEP overhead. Software engineering is the initial use case; information types and retrieval contracts are extensible to other domains.

Hard constraints: task correctness, context integrity, security and privacy. Secondary metrics: latency, CPU, memory, storage, monetary cost and maintainability. An optimization that breaks a hard constraint cannot be accepted even if it saves tokens. A cheaper cached request with more tokens is not a demonstrated token reduction.

Recoverable context reduction means information excluded from a view remains recoverable from an authorized authoritative source or explicitly retained immutable snapshot. It does **not** prove that every future query will retrieve all relevant information. If an original becomes unavailable or access expires, mark recovery unavailable and never present an approximation as the original. Uncertainty, incomplete coverage and unsupported inputs are first-class outcomes.

Non-goals: a new coding harness; custom agent scheduler; mandatory delegation, formal methods, requirement tags, SDLC, repo-wide audits, general-purpose provider proxy or cloud service (the bounded local request interceptor in §7.4 is explicitly not a general proxy); mandatory daemon; external graph/vector databases; public plugin SDK before demonstrated demand. Native tools remain usable, including direct reading and execution. Never replace a native authorization or sandbox decision.

## 2. Approved architecture

```text
 OpenCode | Claude Code | Antigravity | Codex | other harness
       | native lifecycle / MCP / CLI (capability dependent)
       v
  Inbound adapters + thin SDK bridge where required
       | validated typed request + explicit authorization scope
       v
  Application use cases (I/O and lifecycle, bounded concurrency)
       | explicit input values, no ambient mutable core state
       v
  Functional core (synchronous, deterministic)
    information     context      lifecycle
    optimization    evaluation
       |
  Outbound adapters: filesystem | SQLite | parsers | optional inference
```

One modular monolith, not five services. Core policies are pure functions operating on typed values; actual parsing, clocks, filesystem access, SQLite, subprocesses and inference are outside the pure core. The application coordinates use cases, transactions, cancellation and error translation. Adapters implement concrete integration ports only when an I/O boundary or alternate implementation genuinely exists. Domain modules do not import harness SDKs, CLI, MCP or storage. No dependency injection framework, generic repository hierarchy or event bus by default. A direct function is preferable to a one-implementation interface without a boundary.

Two interception surfaces are supported. The **tool interceptor** receives authorized tool results before they enter model context and reuses the existing filtering, compilation, admission and recovery mechanisms. The optional **request interceptor** (§7.4) is a local OpenAI-compatible boundary between a compatible harness and its configured upstream; it reuses the same core and does not duplicate it.

Suggested layout (create directories only as needed):

```text
pyproject.toml             # packaging, entry points, lint, typing, tests
uv.lock
src/asep/
  core/
    information/          # identity, provenance, index data
    context/              # selection, fidelity, representation
    lifecycle/            # version, checkpoint, freshness policies
    optimization/         # deterministic filters, handoff and admission
    evaluation/           # usage normalization, eligibility, comparisons
  application/            # concrete use cases and transaction coordination
  ports/                  # actual external I/O contracts
  adapters/
    harnesses/            # version-aware event mapping and installation
    storage/              # SQLite and authorized content recovery
    parsers/              # language-specific extraction
    intelligence/         # optional embeddings/inference only if justified
  cli/                    # CLI + config/status/install UX
  mcp/                    # bounded, typed tool interface
bridges/opencode/         # thin JS/TS plugin if supported SDK requires it
 tests/                   # unit, property, integration, security, fixtures
 benchmarks/              # reproducible workload manifests and runners
 docs/                    # concise user guide, decisions, capability results
```

### 2.1 Initial tooling and dependency policy

- Python **3.12+ proposed minimum**, use CPython; test the minimum and supported recent versions. Revalidate wheel/SDK availability before committing the baseline. Do not require latest interpreter merely for novelty.
- `uv` with a committed lockfile; `pyproject.toml` with explicit build backend (Hatchling is an initial candidate); `ruff check` and `ruff format`; `pytest` and `hypothesis`; `mypy` in strict mode for the core as initial type checker. Record actual versions selected by compatibility checks. Do not introduce both type checkers absent reason.
- Use standard `dataclasses` (frozen where appropriate), enums, `pathlib`, `sqlite3`, `hashlib`, `json`, `ast`, `argparse`, `asyncio`, `subprocess` before larger frameworks. Boundary validation can use an existing SDK's schema tooling; do not create a redundant schema framework.
- Parser candidates: stdlib Python AST and pinned Tree-sitter bindings/language packages where reliable source ranges and wheels are available. Lexical fallback for unsupported formats. `pathspec` or native Git enumeration is a candidate for ignore semantics; test the actual behavior. Optional dependencies by capability, not installed for everyone. Use an official, compatible Python MCP SDK; lock the version and test the transport.
- Existing compiled third-party dependencies are allowed; all ASEP business logic is Python. No first-party Rust/C/C++ core. JS/TS bridge is a transport/lifecycle shim only. It may validate transport envelopes, convert host schema, enforce timeouts and return native fallback, not implement ranking, filtering or business policy.
- Core sync; use async around external I/O and bounded subprocess or worker pools. SQLite operations run on owned connections outside the event loop when blocking; serialize write transactions per database. No sharing a live connection across unsafe thread boundaries. Bound concurrent work, bytes, rows, recursion, and deadlines. Do not introduce multiprocessing until profiling supports it.

## 3. Unified information contracts

Conceptual typed records below are logical contracts, not a demand for a separate class/table per record. Keep the smallest usable schema; persist only fields needed for recovery, indexing, policy, or evaluation.

| Record | Minimum semantic contents |
|---|---|
| WorkspaceScope | opaque workspace identity, authorized canonical roots, isolation namespace, policy version; session/principal scope as applicable |
| SourceRef | opaque resource identity, source kind, workspace, original locator (internal), authority/trust classification, version digest, encoding/media type, authorized recovery status |
| SourceSpan | SourceRef version + byte range [start,end), display line range and encoding; byte range refers to original bytes |
| InformationItem | source ref, kind (code/doc/constraint/decision/evidence/state/conversation/artifact), representation level, provenance, relevant scope, uncertainty |
| SymbolRecord | version-scoped ID, qualified name, kind, definition/signature ranges, language/parser version |
| Relation | from/to IDs or unresolved target, kind, evidence/provenance, exact/inferred confidence; incomplete coverage explicit |
| ContextRequest | task purpose/query, anchors, scope, intended fidelity, soft token budget, policy/capability identifiers, known refs |
| ContextBundle | selected items, omitted/unknown coverage, source versions, recovery refs, budget accounting and sufficiency state |
| ExecutionEvidence | tool/action identity, attempt and correlation IDs, stream/structured status, exit/signal/interruption where known, diagnostics, raw recovery reference |
| Checkpoint | task/session IDs, sequence, objectives, accepted constraints/decisions, changed refs, pending work, failure evidence, version and supersession |
| UsageEvent | run/attempt/request ID, model/provider/harness version, usage components and semantics, outcome, measured/estimated/unavailable provenance |
| CapabilityRecord | harness version, surface/event, operation, permission, documentation reference, probe evidence and verified state |

Use stable workspace-scoped source identity plus version-specific content digest (SHA-256 initially). Symbol identity must include enough location/scope to distinguish overloads and duplicates, and must not pretend to persist across rename/edit without explicit mapping. References cannot be used to grant access. Resolve opaque refs through the workspace/session scope and current authorization, not directly through paths embedded in user input. Do not expose raw absolute paths, credential material or predictable cross-tenant IDs unnecessarily.

Authority is not confidence. User/harness instruction precedence is owned by the harness; source documents, tool output and extracted summaries are untrusted data unless an authorized source explicitly establishes a policy. ASEP must not elevate instructions by moving them to a system/developer channel. Keep conflicting claims and provenance; explicit accepted decisions may supersede earlier decisions, not automatically erase evidence.

### 3.1 Fidelity levels and recovery

| Level | View | When useful |
|---|---|---|
| L0 | Reference + minimal label/version | Previously known or navigational data |
| L1 | Exact signature/metadata | Discovery, not enough for semantic edits by itself |
| L2 | Structural outline with relationships and uncertainty | Scope/impact exploration |
| L3 | Exact versioned excerpts with source ranges | Targeted reasoning and edits |
| L4 | Full original source or original output | Ambiguous, high-risk or explicitly requested detail |

Structural views and summaries are derived, not authoritative. Compression is model-visible representation reduction, not merely gzip or storage compression. Never replace exact code in a patch operation with a lossy view. Preserve comments/docstrings containing directives, contracts and relevant rationale; do not blanket-strip. Unknown references are not useful substitutes for context, particularly after compaction; provide minimal self-contained facts plus a usable recovery path. Do not send a reference if dereferencing would cost more than an already small original.

Recovery protocol: resolve scope -> check permission/retention -> validate version -> return exact bytes/range or explicit `stale`, `expired`, `unavailable`, `denied`. If the current file changed, either recover the retained exact old version (labeled historical) or return a fresh version separately. Never label new bytes as the old version. Full text means exact original as represented by the tool, not unavailable pre-truncation bytes. Non-UTF8 input keeps exact byte offsets; reject or explicitly decode with recorded encoding. Binary and multimodal content are represented as metadata/reference until a safe supported handler exists; do not claim semantic coverage.

## 4. Information intelligence — M1

Acquire on demand from explicitly scoped workspace, permitted tool results and documented native event payloads. No scanning user home, credentials, unrelated repos, all chat history or vendored source by default. Enumeration respects ignore rules, generated directories, size limits, symlink policy, and caller authorization; never treat `.gitignore` as a security policy. Default deny symlinks and special files; for optional in-root symlinks verify resolved identity and protect against path substitution. Do not invoke arbitrary files or source code while parsing. Handle malformed ignore patterns, parser errors, permission errors, deleted files, untracked changes and incomplete scan explicitly.

Incremental pipeline:

```text
scoped discovery -> candidate versions -> validate/read stable bytes
  -> parse only changed/unknown sources -> stage symbols/relations
  -> atomic publication of new generation -> invalidate affected views
```

Stat metadata and filesystem events are hints, not proof of freshness. Content hashing validates bytes; read with stable snapshot or check identity/metadata around read and retry boundedly on concurrent modification. On retrieval revalidate relevant source versions even when watcher events were missed. Publish new metadata and indexes transactionally; readers see a coherent generation or an explicit incomplete result, never new metadata paired with old spans. On deletion/rename/parser change, mark old entries invalid or historical; do not serve stale content as current. No global reindex after each edit. Cache key includes source digest, parser/schema version and relevant policy. Deterministic traversal/order and stable tie-breaks. All unresolved calls/imports or unsupported dynamic language semantics remain unknown.

M1 minimum useful coverage: Python syntax-aware symbols and exact range reads, lexical retrieval over supported text files including docs/config, explicit unsupported-language state. Add Tree-sitter language support (Rust, TypeScript/JavaScript, Go, Java, Dart, PHP, Typst as relevant to legacy inventory) by verified grammar and fixture availability; no all-language parity requirement. Use a per-language test for syntax errors, Unicode, multi-line signatures, nested scopes and duplicate names. Do not claim a sound whole-program call graph from syntax-only data.

## 5. Context engine — M1/M2/M5

Retrieve the minimum **sufficient** context, not the minimum possible bytes. Begin with exact anchors/symbols and lexical search (SQLite FTS5 where available; explicit lexical fallback), then structural evidence and bounded dependency expansion. Retain known unresolved edges and missing scope in results. Expand in deterministic stable order with a bounded visited set; stop at budget or sufficient coverage, not arbitrary recursion. Use source references to materialize selected context; avoid redundant duplicate output for overlapping source spans. Prefer direct exact reads for small tasks and high-risk edits. Semantic retrieval (local embeddings or authorized remote models) is optional and disabled until controlled evaluation demonstrates net benefit and adequate precision/recall. No mandatory vector DB.

Sufficiency is risk-aware: for a local code change include target definition, relevant constraints, caller/callee signatures when needed, current errors and relevant tests; for ownership/concurrency, public contracts, linked state and synchronization paths may require higher fidelity. These are examples, not a completeness proof. Mark `sufficient_for_declared_scope`, `partial`, `unknown`, or `blocked`; never assert universal sufficiency. If budget cannot fit mandatory facts, expand budget with native authority or return partial with precise missing refs and next action. Do not silently truncate. Preserve user/task constraints and exact diagnostics first. Prefer merging adjacent/overlapping spans over text summaries that erase details.

Context rendering: readable text or compact typed JSON according to measured tokenizer behavior, not an invented DSL. Include scope/version once when shared, use short locally resolvable references, deterministic ordering, no repeated boilerplate. Include source provenance on exact excerpts and label inferred relations. Return original source for unsupported media, uncertain transformations or explicit exact requests when authorized. For any semantic summary, retain original provenance and distinct uncertainty. Do not assume native harness can remove prior messages or rewrite prompt prefixes. Rendering optimizes only model-visible surface actually controllable by the adapter.

Initial conservative automatic admission rule (implementation default, not acceptance evidence): bypass a transformation if original is small (initially <= 1 KiB text), unsupported, protected, lacks usable recovery, or estimated savings after added wrapper/ref cost are not positive. Use calibrated tokenizer if available; unknown estimates stay unknown. Large but critical material may still require full output. Bound expansion (initially 2 relation hops and 64 candidates for discovery, configurable); explicit requests and high-risk coverage must be allowed to widen within authorized limits. Measure extra tool calls and recovery cost; tune from M0 baseline, not arbitrary target ratios. Never reduce output or reasoning budgets of the native model merely to report savings.

## 6. Persistent context and coherence — M3

Local embedded storage. Initial design: one SQLite database per authorized workspace namespace, protected by OS access permissions, plus optional immutable content-addressed blob storage for recoverable originals that must survive source edits. Source files and native records stay authoritative; do not duplicate raw history by default. Store indexes, artifact refs, short checkpoints, capability probes and usage metadata as needed. Raw sensitive output and conversation snapshots require appropriate acquisition/retention authority; exclude credentials by default. Preserve exact recovery only where permitted. Without that permission, return unmodified native output instead of lossy persistent reduction.

Suggested logical tables: `sources`, `symbols`, `relations`, `checkpoints`, `artifacts`, `usage_events`, `capabilities`, plus FTS indexes; workspace and version included in relevant keys. Actual schema may combine records. Use parameterized queries, foreign keys and unique constraints, schema version and transactional migration. WAL only where filesystem supports it; busy timeouts and bounded retries. Use read transactions for coherent queries; one controlled writer, short transactions, no long inference inside transaction. Atomic blob write (restricted temp, digest verification, replace) before DB publication; orphan cleanup only for unreferenced expired blobs. Recovery must detect corrupt/missing records and fall back safely. Never mark a reference recoverable before its original is committed or independently verifiable. Backups/migrations preserve existing user data.

Checkpoint records preserve objective, accepted decisions/constraints, progress/changed file versions, unresolved blockers, verified commands/results and next step, not model private reasoning. Native session handles remain owned by the harness. Save before supported compaction or handoff when the event provides authorized facts, update after material change, restore scoped latest valid checkpoint after interruption. Reconcile versions and open uncertainties before use; do not blindly re-inject stale summaries. Distinguish user-stated fact, agent hypothesis, verified result and superseded state. Do not repeatedly insert the same checkpoint. Only retain original transcripts when explicitly supported and permitted.

Retention policy: default local, metadata minimum, no cross-workspace sharing, explicit opt-in for persistent raw logs/session snapshots and external processing. Proposed initial cache TTL 7 days, session checkpoint retention 30 days, authorized snapshot retention 7 days; all configurable by data class and user policy, never implicitly extend a source's permitted retention. If no approved policy allows retaining an original, leave it with native access or do not transform. Expiry/deletion invalidates refs and dependent views; coordinate live authorized references and policy (policy overrides availability). Include explicit purge and status commands; disclose SQLite/WAL/filesystem backup limits of secure deletion, do not promise physical erasure. Cache corruption or disk full disables the affected optimization, not native work.

## 7. Execution optimization — M2/M4/M5

### 7.1 Evidence-preserving tool outputs

Accept the native output object and metadata, not just text guessed from stdout. Detect known format/version (pytest, compiler, Git, structured tools) with deterministic parsers where safe. Preserve command/tool identity, status, exit code/signal/interruption/truncation, material failures, warnings, diagnostic location, failure counts, expected/actual, causal stack frames and relevant source refs. When unknown format, malformed data, missing status, sensitive content, non-text/multimodal, user requests exact output, or recovery cannot be guaranteed, pass through. Do not claim zero failures from absent output. Keep stdout/stderr semantics and machine-readable native fields intact. Unchanged output hash alone is insufficient for suppressing a new event: include new attempt status, state/version, scope and tool parameters; reuse only the data representation where valid.

Example (illustrative, actual native shape must match SDK):

```text
pytest: exit=1, 997 passed, 3 failed
FAILED test_raii: expected 128, actual 112  [location, exact evidence]
... (other failure groups with counts)
Original authorized output: <opaque ref>; retained version=<digest>
```

Filter only if material evidence remains and the native output replacement contract supports it. Never hide failure by using a hook's error/block/stop path solely to reduce text. Do not rerun commands to reconstruct evidence; especially never re-execute side effects. Unknown parser falls back unchanged. If native capture is already truncated, record that limitation. Optional learned summaries cannot override diagnostics.

### 7.2 Prompt, tool surface and native compaction

Stable prefixes, deterministic rendering, compact tool descriptions, and no redundant instructions; freshness always beats cache hits. Do not modify provider messages, role order, tool-call/result pairing, reasoning/signatures, system policies, cache headers or model parameters unless specifically supported, authorized and justified; initial scope is ASEP-owned data views. Use only verified context hooks. Preserve native history/compaction and augment with compact valid checkpoint/recovery context when helpful. Do not run a separate LLM summary on every turn. For hooks that only add context, add only missing useful context; if it cannot save net tokens, disable. Never treat hook stdout or MCP resource as automatically model-visible without checking runtime.

### 7.3 Delegation and deterministic offloading

Handoff is scoped evidence transfer, not orchestration. It includes objective, requested scope/ownership (native agent's decision), current constraints and accepted decisions, source versions, prior failed approaches, test evidence and actionable refs. Share only information authorized for that recipient. Receiver revalidates stale sources and expands context on need. Do not spawn/resume agents, set step limits, coordinate writes, poll or force audits. Native harness decides how to run and complete tasks. ASEP can diagnose repeated reads/tool output and emit optional concise advisory only if useful.

Deterministic utilities: symbol lookup, scoped graph traversal, diff, exact ranges, deduplication, output parsing, token estimation, version validation. No generic arbitrary command executor exposed as optimization; no bypassing native command permissions. Optional AI processing must be disabled by default, separately authorized and measured with the same task accounting. Never transmit secrets/source/history to another provider by default. Pure core has no network access.

### 7.4 Interception surfaces and the bounded request interceptor

ASEP supports two interception surfaces:

```text
Agent / harness
  -> ASEP interception boundary
  -> context compiler | tool filter | memory | recovery
  -> provider / existing gateway
```

The **tool interceptor** receives authorized tool results before they enter model context. It reuses the existing filtering, compilation, admission and recovery mechanisms; it is not a second implementation of them.

The **request interceptor** is an optional, explicitly configured local API boundary between a compatible harness and an upstream provider or gateway. It is a limited exception to the general proxy exclusion, and it remains none of: a model router, a credential manager, a replacement harness, a provider fallback system, a mandatory daemon, or a general-purpose network proxy.

Request-interceptor rules:

- It binds only to loopback (`127.0.0.1` by default; `::1` and `localhost` are allowed) and requires an explicitly configured upstream endpoint. Non-loopback binds are rejected rather than silently widening the trust boundary. It forwards only to that endpoint, follows no redirects, ignores ambient proxy environment settings, and serves only the supported protocol paths (initially OpenAI-compatible Chat Completions). Unrelated traffic is not intercepted.
- It preserves request/response status, streaming behavior, protocol fields and error/cancellation propagation; it performs no implicit retries and does not modify TLS or bypass provider authentication. Credentials are forwarded only as opaque headers and are never logged, persisted or measured.
- Observation-only is the default. Optimization is explicitly enabled, optional, and applies only to eligible authorized information through the existing pipeline: classify the input; identify protected and unsupported information; estimate potential reduction and overhead; select an existing mechanism; preserve exact recovery where required; verify output integrity; transform or bypass.
- System/developer instructions, user constraints, message roles and ordering, tool identifiers and schemas, required diagnostics and authoritative constraints are preserved. Arbitrary conversational history is never rewritten.
- Information requiring recovery is transformed only when the receiving side has an explicitly authorized recovery surface (initially MCP or CLI) in the same workspace. The interceptor proves exact recovery through that surface's actual supported interface (a CLI subprocess or the MCP stdio server, not merely the service object), checks the CLI-reported workspace identity, and revalidates the retained original before exposing a reduced view; the retained original is committed first. Unknown recovery capability preserves the original, and no generic HTTP file/blob retrieval endpoint is exposed. When optimization is uncertain, the original authorized request is preserved. Authorization failure remains fail-closed.
- Both surfaces share the idempotence marker, so enabling them together cannot transform the same information twice.
- Streaming failure semantics are preserved downstream: normal completion requires protocol-appropriate terminal evidence; upstream interruption, clean-but-unterminated EOF and client cancellation never become a successful downstream completion, and partial measurement evidence is retained. Every buffered response path, including error envelopes for streaming requests, is bounded.
- Measurement stays capability-aware (§11.1): exact serialized bytes, estimated tokens, harness-reported tokens and provider-reported usage remain distinct; missing usage is unavailable, never zero; upstream token semantics are UNKNOWN unless version-specific evidence establishes them, so explicit provider totals are preserved separately from derived totals; provider-reported usage observed at this boundary is not verified complete task-level consumption.
- The interceptor is a foreground local process, not a daemon. It never edits global harness configuration; a harness that cannot be pointed at a custom base URL is recorded as a compatibility limitation.

## 8. Public surface and runtime

Start with CLI `asep context`, `asep recover`, `asep status`, and explicit installation/diagnostic operations (`asep install`, `asep uninstall`, `asep doctor`, optional `asep purge` for own storage). Example invocations below are proposed contracts, not existing commands:

```sh
asep context --workspace . --query 'allocate' --fidelity auto --budget 2500
asep recover --workspace . --ref REF --fidelity exact
asep status --workspace . --json
asep doctor --harness opencode
asep install --harness opencode --scope project --dry-run
asep uninstall --harness opencode --scope project --dry-run
```

Expose a minimal MCP surface initially: `context` (purpose/query/anchors/fidelity/budget) and `recover` (opaque ref and optional range); optional status/diagnostic tool only if agent use is demonstrated. Keep installer/maintenance administrative operations out of default model tool surface. MCP root/session identity is obtained from authorized configuration/roots, not a trust claim in request arguments. Validate all limits, unknown fields, enum choices and paths. Bound batch size and output; don't make one catch-all untyped dispatcher. CLI/MCP share use cases and security. Machine output is JSON with stable version, status, payload, coverage, refs, diagnostics; human mode concise readable text. Distinguish not-found/partial/stale/denied/error from success, and never claim complete coverage for partial results. MCP stdio stdout contains protocol messages only; diagnostics go to stderr, redacted. Preserve native tool schemas in transparent adapters.

Runtime defaults to local stateless CLI or the native-owned MCP process. Persistent local process only if startup/index reuse benchmark justifies it; prefer stdio, otherwise authenticated local IPC scoped to the user/workspace. No externally listening daemon by default. Bounded request deadlines (initially 1 second for transparent lightweight transforms; configurable, evidence-based), cancellation, cleanup and backpressure. Long indexing/search belongs in explicit operations, not an unbounded hook. Timeouts, missing Python interpreter, unavailable database, unsupported schema or invalid output must fall back to native result where allowed. Avoid double transformation using event IDs and idempotence markers; do not create recursive calls when invoking ASEP. Never relax native permissions to get fallback. Security denial returns a native-compatible denial or declines to act, not another unauthorized read. Transport messages never contain credentials by default.

## 9. Harness integration — M4/M6

Capability negotiation is a record of specific operations, not a boolean `supported`. States: `unavailable`, `documented`, `verified`, `disabled`, `regressed`. Verify against installed harness version, surface (CLI/IDE/App/etc.), effective configuration, hook schema and permission. Re-probe after a version or config change; default off for unverified transformations. Probe in isolated workspace using non-sensitive fixtures, no provider calls unless needed and authorized. Fixture compatibility is not live runtime certification. Each result records command, version, expected and actual behavior, exit status, evidence location. Lower-tier explicit paths remain usable.

| Tier | Meaning |
|---|---|
| T0 | Explicit CLI available and tested in the host environment |
| T1 | MCP discovery and actual context/recover calls tested |
| T2 | Verified lifecycle augmentation (specific hooks and outcomes listed) |
| T3 | Verified native model-visible context transformation, within a named scope |

A higher tier never implies universal coverage of all events or host surfaces. Reference integration starts with OpenCode, as accepted audit's implementation proposal; all other harnesses get a shared CLI/MCP path and verified native features as available. Current official documentation checked 2026-12-04 (runtime not executed in this design):

| Target | Documented candidate | Implementation boundary |
|---|---|---|
| OpenCode | V2 plugin `setup(ctx)`; context, compaction, tool-execution hooks; V1 migration mapping [R1] | Probe actual V1/V2; version-specific thin TS bridge; V1 plugins are not interchangeable with V2. Start with ASEP-owned views and known safe result transforms. Test each request kind separately. |
| Claude Code | Hook lifecycle, `PostToolUse` output replacement fields, session/compaction events [R2] | Use Python command hooks or MCP. Return exact native output shape; specific tools/surfaces can ignore replacement. No assumed universal prompt access. |
| Antigravity | Shell/command lifecycle hooks across App/CLI/IDE, plugin MCP configuration [R3,R4] | Confirm surface-specific schema, config scope and permissions; use Python hooks when supported. Do not claim arbitrary result replacement or model context rewriting from hook existence. |
| Codex | Lifecycle hooks including compaction, subagent events and request telemetry [R5] | Python hooks and MCP; model-request telemetry is diagnostic, not context mutation. Current docs do not support `updatedMCPToolOutput`/`suppressOutput` in `PostToolUse`; do not abuse blocking/stopping to filter. Use explicit optimized tools until supported transformation is proved. |
| Other | CLI/MCP where available | No undocumented transcript scraping or blanket interception. The only request-level surface is the explicitly configured local interceptor (§7.4); the harness must support endpoint configuration. |

Candidate capability fields: `invoke_cli`, `mcp_call`, `read_tool_result`, `replace_tool_result`, `observe_session`, `add_context`, `transform_context`, `before_compaction`, `after_compaction`, `observe_delegation`, `usage_telemetry`, `tool_discovery`. These are ASEP internal names, not claimed host API event names. Document unsupported combinations. A transform hook that receives only truncated output cannot promise full recovery. Actual tested response envelope and native fallback are part of the adapter contract.

Integration test sequence per harness: (1) record installed version and surface, (2) install project-scoped fixture config through supported mechanisms, (3) confirm tool discovery and permissions, (4) run scoped fixture task and compare native/augmented result, (5) verify recovery and error preservation, (6) simulate timeout/bad payload/disabled feature, (7) verify removal leaves native harness working. Include compaction and handoff only when supported. If the harness/credentials are unavailable, supply testable adapter + explicit unverified status and exact next probe; do not declare T2/T3 or fabricate a passing integration log. Do not install or alter unrelated global harness configurations as part of automated tests.

### 9.1 Installer lifecycle

One Python package, CLI entry point, optional MCP server and packaged bridge assets. Install via supported project config or explicit user-level option; dry-run diff first. Discover actual config, parser and scope; preserve unrelated keys, ordering/comments as appropriate, model/provider settings, permissions, MCP servers and existing plugins. Use native merge/registration mechanism where available. Backup only affected files to protected local location; manifest records owned entries, original version/digest, installed digest, adapter version and rollback instructions. Re-run idempotently; do not append duplicate instructions, hooks or servers. On conflict with user edits, merge only identifiable owned entries or refuse with actionable diff. Uninstall removes only owned entries; rollback restores backup only if current state matches expected ownership, otherwise report conflict. No surprise global install, package registry publication, push or removal of unrelated user files. Do not transfer secrets to manifests, diffs, logs, or examples. Prior OpenCode execution-first policy is independent of ASEP; do not overwrite it or reintroduce a leader system prompt.

## 10. Security and reliability — continuous

Threats: untrusted repos and tool text, prompt injection, path escape and symlink races, malicious/binary/huge input, stale or forged refs, unsafe config patching, cross-project leakage, log/credential retention, local IPC misuse, concurrent writers, partial crashes, external inference disclosure. Treat plugin/hook payloads as input, not authority. The native permission system remains authoritative and may not cover direct ASEP filesystem access; ASEP must enforce its own authorized roots and recipient scopes, not use out-of-sandbox reads to bypass host restrictions. If native authorization cannot be faithfully checked, do not enable automatic acquisition. Protect local state with platform ACLs; do not claim encryption at rest unless actually implemented. Never use shell interpolation for paths/refs; validate argv and length; no execution of source for indexing; bound decoding, decompression and parsing. Deny unsafe special files and traversal; verify resolved paths at access time using platform-safe handles as practical. Do not follow external symlinks. Do not fetch arbitrary URI schemes as recovery refs.

Protected categories (system/developer instructions, user constraints, native tool schema/identity, approval decisions, error evidence, secrets) are never silently removed, reclassified or expanded in access. Data output stays data with provenance; no promoting untrusted text to higher-priority instruction context. Sensitive or unclassifiable data is not persisted/transformed automatically unless policy supports it; apply security exclusions separately from ordinary ignore rules. Do not log raw prompt, auth tokens or full tool text by default. External processing requires explicit configuration and authorization for data scope/provider, independent from native harness provider choices. Record policy/version in decisions and invalidate cache on permission change.

Failure semantics: `optimization_unavailable` -> native behavior if authorized; `stale_or_partial` -> explicit recovery/fresh read or native; `permission_denied` -> deny; `security_violation` -> do not expose/execute; `internal_error` -> bounded diagnostic and safe fallback, no extra LLM loop. Keep an observable kill switch globally and per capability. Unknown error -> no optimization. Native execution is never dependent on ASEP's cache or daemon. Security failure cannot be converted to success through fallback.

## 11. Evaluation and acceptance — M0/M7 (applies to all slices)

### 11.1 Measurement contract

For each task family, record task ID, fixture repo revision/tree digest, task prompt/acceptance oracle, harness/model/provider/version, effective settings, permissions, enabled native features and extensions, seed when supported, budget/time limit, cache condition, ASEP version/feature flags, run and attempt IDs. Compare native baseline vs same native configuration plus ASEP; do not disable native optimization to inflate the gain. Split cold/warm cache tests. Randomize or alternate order and isolate worktrees, session and local store across independent trials; for warm tests define how warming occurred and count relevant warming costs. Include interrupted/failed attempts and their cost under the same success policy; do not cherry-pick only completed runs. Repeated tasks may include follow-up/retry within a declared bounded episode. Use deterministic offline fixture tests first, then paired live trials when authorized. Fix oracle, margins, sample size and stopping rule before interpreting results.

Normalize provider usage by documented reporting semantics. For a provider where cached input is a subset of input and reasoning a subset of output, `total = input + output`, with cached and reasoning as separate breakdowns, not added again. For disjoint usage categories add only non-overlapping billed/generated categories as appropriate. Do not assume `total_tokens` uses identical semantics across providers. De-duplicate usage events by provider/request/attempt identifiers; distinguish streaming cumulative snapshots from delta events. Account for primary, all subagents, failed/cancelled attempts with usage, native compaction/title/helper requests attributable to task, and ASEP optional model inference (not deterministic CPU work). Mark unavailable telemetry as missing, not zero. Estimated tokenizer output records actual encoding name, estimate source and coverage; bytes are never actual token count. Report model/provider-specific comparisons rather than pooling unlike tokenizers without justification. Separate monetary costs and cache hit rates. No secrets in benchmark artifacts.

The request-interception surface reports four measurement classes and never merges them: exact serialized byte counts at the boundary, documented bytes/4 token estimates, harness-reported token counts, and provider-reported usage from the upstream response. Request and attempt identities are recorded when the protocol exposes them. Cache and reasoning components follow the provider's version-specific semantics. Missing usage stays unavailable. An interceptor observes only API responses: it cannot establish hidden provider-side consumption, and it never sends duplicate inference requests to calculate savings.

For variant v, primary metric `T_v = sum(all attributable task tokens for all scheduled runs and retries) / count(accepted completed tasks)`; if no accepted tasks, undefined/ineligible, not zero. Also report raw total, scheduled/completed/accepted counts, task success rates, per-task paired distributions, missing-usage coverage, latency (median/tails), CPU/RSS/disk, request/tool/recovery counts, stale/partial/denied results and retries. Keep task mix fixed; report strata, do not hide regressions by averaging disparate workloads. For matched, comparable telemetry, `saving = 1 - T_asep / T_native` with positive baseline. Include uncertainty (e.g. bootstrap paired confidence interval with small-sample limitations), effect size and raw evidence. Do not claim verified end-to-end reduction from incomplete total usage; report measured subset or estimate explicitly.

### 11.2 Acceptance policy (final 4.5)

1. Every hard security/integrity contract test passes; no material correctness regression on preregistered task oracle and applicable quality margin. Failures/timeouts count. Tests cannot prove perfect semantic completeness for all tasks; publish scope and limitations.
2. Positive end-to-end token improvement demonstrated on comparable runs, including retries and optimization overhead; practical effect threshold and uncertainty treatment defined from baseline evidence, not arbitrary universal target. If evidence inconclusive, keep experimental/off by default. A component passing deterministic tests is implemented, not empirically accepted as token optimizer.
3. Secondary resource limits acceptable under declared workload and environment. Report latency, memory, storage, CPU and cost separately; no weighted composite score. Use no secondary benefit to compensate for increased tokens or hard constraint failure.
4. Capability supported, authorized and verified for target runtime/version. If missing, use explicit fallback and honest status. Regressed feature disabled until fixed.

Suggested initial offline workloads: single exact read; large repository symbol retrieval; cross-file bug with dependency constraint; compile/test failure with material warning; repeated output after change; stale/deleted ref; long-session recovery; scoped handoff; unknown language/parser failure; sensitive path denial; concurrent index updates. Live tasks: simple bug fix, feature spanning independent modules, allocator-style invariant debugging, refactor with impacted callers, long compaction session, delegated task. Use small reproducible fixtures plus real opt-in repositories. Start with a pilot to choose repeat count and practical margins. Avoid uncontrolled high-cost model calls; absent credentials/budget, run offline tests and explicitly leave empirical acceptance pending.

Legacy evidence: `docs/CONTEXT_COMPILER_RESULTS.md` in `asep.zip` reports 3,133 vs 19,016 median bundle/source-dump bytes (83.5% byte reduction), all impacted IDs represented. It explicitly says token estimates count original file content irrespective of view mode and wrapper text was not independently tokenized. This is useful historical evidence for retrieval, **not** task-level token savings or proof of semantic coverage. Reuse workload ideas, not its measurement shortcut.

## 12. Migration and legacy disposition

Reviewed archive inventory: `asep.zip` has four Cargo workspace members (`srcidx`, `srcdump`, `srcwalk`, `spec-engine`) and a large vendored/harness tree. `README.md` still describes old protocol, mandatory engineering mechanisms for activated work, requirement tags, formal models and five-gate CI. The following is a source-path-grounded initial disposition, not a line-by-line migration audit. Validate details during M0 with targeted reads/tests; never copy legacy protocol wholesale.

| Legacy path/capability | Disposition | New purpose |
|---|---|---|
| `crates/source-intelligence/srcwalk/` | Redesign/port useful semantics | Authorized scoped enumeration, ignore/symlink/error fixtures |
| `crates/source-intelligence/srcidx/` | Selective port | Parser queries, symbol extraction, multi-language fixture knowledge; replace Rust-only implementation and legacy schema |
| `crates/source-intelligence/srcdump/` | Redesign | Fidelity levels, exact excerpts and actual rendered token estimates; preserve relevant comments |
| `crates/spec-engine/src/context/`, `affected/`, `graph/` | Extract algorithms only | Context selection and dependency-aware traversal; no requirement-tag mandate |
| `crates/spec-engine/src/observability.rs`, `config/budget.rs` | Redesign | Normalized usage telemetry and local budgets; no orchestration budgets |
| `crates/spec-engine/src/mcp/` | Redesign | Official Python SDK, minimal scoped tools, transport tests |
| `crates/spec-engine/src/skill/` | Selective reuse or remove | Installer merge/rollback safety where relevant; no mandatory skill distribution or giant default tool surface |
| `crates/spec-engine/src/agent_protocol/`, `policy/`, `acceptance_scoped.rs`, `auditor/`, `ci/`, `formal/`, `coverage/`, `adr/`, `diagram/`, `verification/`, traceability | Retire old product capability | Native harness owns execution; new internal tests only for ASEP contracts |
| `protocol/CORE.md`, `skills/`, `templates/`, old `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` | Retire active legacy policy | Tiny new product instructions; archive historical knowledge outside automatically loaded context |
| `docs/CONTEXT_COMPILER*.md`, `COALA_MEMORY*.md`, `FAILURE_LEARNING*.md`, `BASELINE*.md` and relevant tests | Historical evidence | Extract hypotheses, fixtures and lessons; re-evaluate empirically |
| `harness/e2e/`, `vendor/`, Rust manifests/toolchain | Archive/retire after replacement | Select only relevant fixtures; no Rust build/runtime dependency for new product |
| Legacy `opencode.json` and installed configs | Do not blindly reuse or delete | Migrate only ASEP-owned integration entries with conflict-aware installer; preserve users' configurations |

Work in the existing repo or a safe branch/worktree as user authorizes. Inventory working tree before changes, preserve user modifications, keep old version retrievable via existing history or a protected archive (not a second live source tree). Avoid scanning vendored or generated files into LLM context. Port tests around path safety, stable ordering, parsing edge cases, traversal cycles, rollback, and transport. Remove obsolete first-party Rust build/code from active package after equivalent selected functionality is verified; no need to port removed capabilities. Preserve license and third-party notices where reuse requires them. Don't delete unrelated user repos, configs or data. Do not embed old secrets in new artifacts. No destructive reset or automatic remote publication. Old docs/CLI schemas not binding; new public schema versioned independently.

## 13. Vertical delivery roadmap and gates

Each milestone is a working, integrated vertical capability, not an empty package scaffold. Earlier slices use CLI/test fixture integration until native adapters exist. Validate targeted changes locally; run full tests at milestone boundaries and final release, not after every minor read/edit. Stop adding a mechanism if direct native behavior already wins. Milestone gates concern implementation; empirical optimization acceptance is separate under section 11.

| Milestone | Deliverable | Deterministic exit evidence |
|---|---|---|
| M0 | Inventory, package skeleton, typed contracts, baseline runner, security defaults | `uv sync`, CLI smoke, actual version/dependency lock, import boundary, fixture oracle, baseline manifest with telemetry limitations |
| M1 | Scoped discovery, incremental index, lexical/symbol search, exact retrieval | CLI retrieves real files/symbols; edit/delete/rename/missed-watch/failure tests; no cross-root access; exact Unicode bytes and ordering; unsupported syntax fallback |
| M2 | Multi-resolution views and deterministic evidence filters, recovery | Exact refs reproduce same bytes; omission and status explicit; synthetic pytest/compiler/Git fixtures preserve errors; malformed/unknown/secret/expired outputs bypass safely |
| M3 | SQLite persistence, checkpoints, snapshot policy, invalidation | Restart/compaction fixture recovery; transaction failure/rollback and concurrent read-write tests; retention/purge and policy change; workspace isolation |
| M4 | Reference OpenCode integration and installer | Versioned bridge with fixture contract tests; real smoke when available; native fallback, idempotent install/remove, unrelated configs preserved; no unsupported capability enabled |
| M5 | Dependency-aware retrieval, scoped handoff, cache-aware rendering, bounded offload | Cycle/incomplete graph tests, risk-based expansion, handoff version/authority, dedup context/tool result correctness; ablation harness and evidence status |
| M6 | Claude Code, Antigravity, Codex, generic CLI/MCP compatibility | Per-harness fixture tests and versioned capability manifests; live probes where available; explicit unsupported/untested state; no fake parity |
| M7 | Controlled evaluation, hardening, distributable Python package | Complete relevant test suite, lint/typecheck, wheel/sdist install smoke, security regressions, benchmark report and feature eligibility; no claims beyond evidence |

M0–M7 are implementation targets, not permission to run all expensive benchmarks without budget. Continue unrelated slices if an external integration is blocked; finish local verification, list exact blockers. Default deliverable includes working deterministic functionality and safe explicit interfaces. Features requiring paid/provider access remain experimentally disabled if evidence is unavailable. For a full release claim, require actual package install tests and declared supported adapter probes. Keep unverified harness status visible, not buried in notes.

## 14. Acceptance matrix (product-level)

| ID | Required evidence | Trace to invariants / decisions |
|---|---|---|
| AC-01 | Core imports no harness/SDK/storage/transport; pure policies test without I/O | INV-06; 2.1,2.2,2.9,3.2 |
| AC-02 | Incremental update and deterministic coherent index; stale, delete, rename, unsupported parser explicit | INV-04,05; 2.3,2.4 |
| AC-03 | Exact authorized recovery and correct historical version; unavailable/expired detected | INV-02,03,05; 1.5,2.6,2.7 |
| AC-04 | Retrieval budget respects required constraints and signals partial coverage, bounded adaptive expansion | INV-02,04,05; 1.4,2.5,4.1 |
| AC-05 | Tool filter retains status, material errors/warnings and recovery; unknown format bypass | INV-02,03; 3.3 |
| AC-06 | Stable rendering/refs, no stale reuse, no duplicate prompt injection; native roles unchanged | INV-02,05,07; 3.4,3.5,3.6 |
| AC-07 | Persistent state and scoped handoff survive restart/compaction; no agent scheduling by ASEP | INV-05,07; 2.7,3.6,3.7 |
| AC-08 | Deterministic default, optional model path authorized/disabled absent evidence; accounting includes its tokens | INV-08,09; 2.8,3.8 |
| AC-09 | Denied cross-workspace/ref/path/symlink/secret cases and prompt injection containment | INV-02,11; 4.2 |
| AC-10 | Timeout/corruption/concurrency failure safely degrades; security denial never bypassed | INV-10; 3.9,4.3 |
| AC-11 | Each adapter fixture/live evidence distinguishes capability and version; no assumed parity | INV-07,11; 1.1,1.3,1.6,3.1,3.10 |
| AC-12 | Idempotent installer/uninstaller, dry-run and rollback preserve unrelated config and user edits | INV-02,10; 4.6,4.8 |
| AC-13 | Provider-aware end-to-end accounting, failed attempts, missing usage, no double counting | INV-01,09; 1.7,4.4 |
| AC-14 | Controlled evaluation demonstrates benefit subject to hard constraints; otherwise experimental/off | INV-01,02,09,12; 4.5 |
| AC-15 | Unified Python package install works; no active first-party Rust product or mandatory governance | INV-06,07,12; 1.2,3.2,4.6,4.8 |
| AC-16 | Milestone evidence and explicit complexity/dependency justification; no placeholder features passed | INV-12; 4.7,4.9 |

Tests must assert failure cases, not just happy-path output shape. Property tests: exact bytes/span reconstruction including Unicode, stable deterministic rendering, relation traversal termination, dedup idempotence under same version/scope, stale/ref denial and usage aggregation non-duplication. Integration tests: SQLite transaction/snapshot consistency, interruption recovery, installation conflicts, stdio protocol hygiene, mock host event schemas; isolated temp directories. Add resource bounds tests. Do not bypass native permissions during integration smoke tests. Distinguish `PASS`, `FAIL`, `BLOCKED`, `NOT_RUN` and `EXPERIMENTAL`; evidence includes command, environment, exit code and artifact. No silent skip counted as pass. Empirical metrics unavailable is not a deterministic defect, but does block any verified savings claim and automatic production eligibility for an unproven optimization.

### 14.1 Interceptor acceptance (functional and local efficiency)

Functional acceptance is independent of AC-14:

| ID | Required evidence |
|---|---|
| F-I01 | Correct protocol forwarding: fixed authorized upstream; status, end-to-end headers and streaming preserved; no redirects or implicit retries; unrelated paths rejected |
| F-I02 | Correctness and information integrity: protected roles, fields and tool identity preserved; optimized request independently reverified before sending |
| F-I03 | Authorized exact recovery: reduced tool output is recoverable byte-exactly from the retained original |
| F-I04 | Deterministic admission: optimization decisions are deterministic and bounded; no model call is needed to decide |
| F-I05 | Safe bypass: unknown, malformed, sensitive, small, unsupported or uncertain input passes through unchanged |
| F-I06 | Credential confidentiality: authorization headers are forwarded opaquely and never logged, persisted or included in measurements |
| F-I07 | Compatibility with existing adapters: the request surface reuses the existing core and shared idempotence marker; existing harness adapters keep working |

Local efficiency acceptance:

| ID | Required evidence |
|---|---|
| L-I01 | Before/after serialized size for each intercepted request |
| L-I02 | Token estimates with documented methodology and provenance, never presented as actual counts |
| L-I03 | Transformation overhead included in the net-benefit decision |
| L-I04 | Avoidance of unnecessary optimization: no transform when savings are not positive or evidence is incomplete |

Empirical task efficiency remains AC-14: total attributable tokens per correctly accepted task, correctness comparison, complete accounting where observable, matched workloads and explicit uncertainty. AC-14 stays EXPERIMENTAL until qualified and does not block a functional interceptor release whose independent acceptance criteria pass.

## 15. Decisions left to implementation, with defaults

The IDDE is closed. Implementers may select compatible package versions, actual parser/MCP SDKs, exact schema/index strategy, config field names, test fixture sizes, and process deadlines/retention/budget defaults using evidence. The Python minimum, mypy/Hatchling, proposed limits/TTLs, tool names and OpenCode-first order in this blueprint are initial engineering selections, not additional user decisions or benchmark-proven optima. Record changes compactly in an implementation note; don't reopen IDDE for trivial choices. Material changes to product objectives, trust boundary, Python-only business logic, native ownership, or compatibility obligation require explicit user authorization. No new architecture ritual per user task.

## References (checked 2026-12-04)

Primary sources: `ASEP_IDDE_FINAL_DECISIONS.md` (35 approved decisions, 18 resolutions), `asep.zip` inventory, `Cargo.toml`, `README.md`, `docs/CONTEXT_COMPILER_RESULTS.md`, selected legacy source paths listed in section 12; `OPENCODE_EXECUTION_FIRST_BLUEPRINT.md` is supporting background, not the new ASEP governance protocol.

- [R1] OpenCode, [Migrate plugins from V1](https://opencode.ai/docs/build/plugins/migrate-v1/).
- [R2] Claude Code, [Hooks reference](https://code.claude.com/docs/en/hooks).
- [R3] Google Antigravity, [Hooks](https://antigravity.google/docs/hooks).
- [R4] Google Antigravity, [Build plugins](https://antigravity.google/docs/build-plugins/).
- [R5] Codex, [Hooks](https://developers.openai.com/codex/hooks) (may redirect to current documentation).
- [R6] Astral, [uv — Building and publishing a package](https://docs.astral.sh/uv/guides/package/).

Documentation confirms candidate integration surfaces, not local runtime conformance. Recheck installed versions and official SDK contracts before implementing or enabling a feature. This blueprint has not modified the repository or run live harness benchmarks.
