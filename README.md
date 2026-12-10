# ASEP

ASEP is a Universal Context Efficiency Layer: recoverable, authorized
context reduction for existing coding harnesses. Its objective is minimizing
total task-level model tokens subject to context integrity, task correctness,
security, and privacy — never trading those constraints for savings.

- Business logic is Python (synchronous typed functional core, modular
  monolith, SQLite). Harnesses keep execution ownership and permissions.
- Reduced views keep provenance and exact recovery refs; unavailable or
  stale originals are reported, never approximated as the original.
- Automatic optimizations stay off until supported, authorized, and
  empirically justified. See `docs/redesign/CAPABILITY_MATRIX.md`.
- Evidence-driven status and acceptance ledger:
  `docs/redesign/IMPLEMENTATION_STATUS.md`.
- Design baseline: `docs/redesign/ASEP_IDDE_FINAL_DECISIONS.md` and
  `docs/redesign/ARCHITECTURE.md`.

Install (requires Python ≥ 3.12 and `uv`):

```sh
uv sync --locked
uv run asep --help
uv run asep context --workspace . --query allocate --budget 2500
uv run asep recover --workspace . --ref <ref>
uv run asep doctor --harness opencode
uv run asep install --harness opencode --scope project --dry-run
```

MCP (stdio) exposes two bounded tools, `context` and `recover`. The
workspace is fixed when the server launches (never taken from tool
arguments):

```sh
uv run asep mcp --workspace .
```

Optional request interceptor for OpenAI-compatible Chat Completions (a local
boundary that forwards only to the configured upstream and never edits
harness configuration):

```sh
uv run asep intercept --workspace . --upstream https://api.example.com/v1/chat/completions
# optimization is opt-in and requires an authorized recovery workspace:
uv run asep intercept --workspace . --upstream https://api.example.com/v1/chat/completions \
  --optimize --recovery-surface mcp --record .asep/intercept.jsonl
```

Point the harness base URL at `http://127.0.0.1:8765/v1`. Only loopback binds are
supported. Observation-only is the default; only `/v1/chat/completions` and
`/chat/completions` are served, and optimization additionally requires an
authorized recovery surface in the same workspace (`--recovery-surface
mcp|cli`). Measurement records contain counts and provider-reported usage,
never prompts, tool text or credentials.

Output modes: human-readable text by default, stable JSON envelope with
`--json`. Recovery exit codes: 0 ok, 2 stale/expired/unavailable,
3 denied/not-found, 4 store/internal error. Insufficient budget returns
`partial` coverage with explicit omitted refs, or an explicit
blocked/`budget-unsatisfiable` response when mandatory evidence cannot fit
— never silent truncation or an oversized bundle.

## Harness integration (project scope only)

```sh
uv run asep doctor --harness opencode
uv run asep install --harness opencode --dry-run   # review the plan first
uv run asep install --harness opencode
uv run asep uninstall --harness opencode
```

Supported harnesses: `opencode`, `claude-code`, `codex`, `antigravity`.
Installs are dry-run-capable, idempotent, backup-backed, and remove only
ASEP-owned entries; unrelated configuration is preserved. Automatic
tool-result transformation stays **off** unless explicitly enabled in the
adapter configuration (see `docs/redesign/CAPABILITY_MATRIX.md` for the
per-capability fixture/live evidence; Codex and Antigravity `PostToolUse`
have no documented replacement field, so ASEP observes there and the
supported path is the explicit MCP/CLI tools).

## Privacy and local state

- All state is local: `<workspace>/.asep/` (SQLite index, checkpoints,
  optional snapshots, installer backups/manifests). Nothing is sent to a
  provider; the core has no network access.
- Credential material (`.env`, keys, certificates, credential files) and
  `.git` internals are denied by policy at index, context, and recovery
  time. Symlinks are not followed.
- Exact originals are retained only with opt-in snapshots
  (`ASEP_SNAPSHOT_BLOBS=1`); otherwise recovery honestly reports
  stale/unavailable instead of approximating.
- `asep purge` removes expired checkpoints/snapshots; `asep purge --all`
  removes ASEP's own state directory for the workspace. Secure-deletion
  limits of SQLite/filesystem backups apply (no erasure promise).

## Development

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict src/asep
uv run pytest -q
uv build
python3 benchmarks/run_offline.py   # offline ablation; estimates, not savings
```

Status of every milestone/acceptance row with evidence:
`docs/redesign/IMPLEMENTATION_STATUS.md`. Empirical token-savings
certification (AC-14) remains experimental/off until a controlled,
authorized live evaluation demonstrates it under the hard constraints.
The paired-evaluation harness keeps oracle fixtures outside the model's
writable scope, but treats execution isolation as UNKNOWN: a subprocess,
temp dir and timeout are not a sandbox. See
`docs/redesign/STABILIZATION_LEDGER.md` for the latest C01–C06 closure.

Version 1.0.0. No first-party Rust is required at runtime.
