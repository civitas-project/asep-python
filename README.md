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

MCP (stdio) exposes two bounded tools, `context` and `recover`:

```sh
uv run asep mcp --workspace .
```

Version 1.0.0. No first-party Rust is required at runtime.
