"""Per-workspace SQLite persistence (ARCH §6).

One database per authorized workspace under `<workspace>/.asep/`, plus
optional content-addressed blob snapshots. Writes are single short
transactions (`BEGIN IMMEDIATE`); readers use owned connections and observe
one coherent generation. A failed publish rolls back: new metadata is never
paired with old spans.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from asep.core.information import Relation, SourceSpan, SymbolRecord
from asep.core.lifecycle import Checkpoint

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources (
    ref_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    relpath TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    version_digest TEXT NOT NULL,
    encoding TEXT NOT NULL,
    parser_name TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    size INTEGER NOT NULL,
    stat_ino INTEGER,
    stat_mtime_ns INTEGER,
    stat_ctime_ns INTEGER,
    trust TEXT NOT NULL DEFAULT 'workspace',
    generation INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS symbols (
    symbol_id TEXT PRIMARY KEY,
    ref_id TEXT NOT NULL REFERENCES sources(ref_id) ON DELETE CASCADE,
    qualified_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    language TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    span_start INTEGER NOT NULL, span_end INTEGER NOT NULL,
    line_start INTEGER NOT NULL, line_end INTEGER NOT NULL,
    sig_start INTEGER, sig_end INTEGER, sig_line_start INTEGER, sig_line_end INTEGER,
    generation INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(qualified_name);
CREATE INDEX IF NOT EXISTS idx_symbols_ref ON symbols(ref_id);
CREATE TABLE IF NOT EXISTS relations (
    from_id TEXT NOT NULL,
    to_name TEXT NOT NULL,
    to_id TEXT,
    kind TEXT NOT NULL,
    confidence TEXT NOT NULL,
    provenance TEXT NOT NULL,
    generation INTEGER NOT NULL,
    PRIMARY KEY (from_id, to_name, kind, provenance)
);
CREATE TABLE IF NOT EXISTS checkpoints (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    objective TEXT NOT NULL,
    constraints_json TEXT NOT NULL DEFAULT '[]',
    decisions_json TEXT NOT NULL DEFAULT '[]',
    changed_refs_json TEXT NOT NULL DEFAULT '[]',
    pending_json TEXT NOT NULL DEFAULT '[]',
    failures_json TEXT NOT NULL DEFAULT '[]',
    next_step TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    superseded_by INTEGER
);
CREATE TABLE IF NOT EXISTS blobs (
    digest TEXT PRIMARY KEY,
    ref_id TEXT NOT NULL,
    relpath TEXT NOT NULL,
    size INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    payload_json TEXT NOT NULL,
    recorded_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS blob_refs (
    digest TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    relpath TEXT NOT NULL,
    PRIMARY KEY (digest, ref_id)
);
CREATE TABLE IF NOT EXISTS capabilities (
    harness TEXT NOT NULL,
    version TEXT NOT NULL,
    surface TEXT NOT NULL,
    operation TEXT NOT NULL,
    state TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (harness, version, operation)
);
"""


class CorruptStoreError(RuntimeError):
    """Local state is corrupt or from an unsupported schema version."""


class StaleGenerationError(RuntimeError):
    """A concurrent publisher advanced the generation; caller must retry."""


@dataclass(frozen=True)
class SourceRow:
    ref_id: str
    workspace_id: str
    relpath: str
    kind: str
    version_digest: str
    encoding: str
    parser_name: str
    parser_version: str
    size: int
    generation: int
    stat_ino: int | None = None
    stat_mtime_ns: int | None = None
    stat_ctime_ns: int | None = None


@dataclass(frozen=True)
class ParsedSource:
    ref_id: str
    relpath: str
    kind: str
    version_digest: str
    encoding: str
    parser_name: str
    parser_version: str
    size: int
    symbols: tuple[SymbolRecord, ...] = ()
    relations: tuple[Relation, ...] = ()
    stat_ino: int | None = None
    stat_mtime_ns: int | None = None
    stat_ctime_ns: int | None = None
    body: str = ""  # exact UTF-8 text for FTS; "" when not indexable as text


class WorkspaceStore:
    """Owned-connection SQLite store rooted in one workspace's `.asep` dir."""

    def __init__(self, root: Path, db_path: Path | None = None) -> None:
        self.root = root.resolve()
        self.state_dir = self.root / ".asep"
        self.db_path = db_path.resolve() if db_path is not None else self.state_dir / "asep.db"
        self.blobs_dir = self.db_path.parent / "blobs"
        self._fts_ok: bool | None = None

    # -- connections -----------------------------------------------------
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            try:
                conn.execute("PRAGMA journal_mode = WAL")
            except sqlite3.OperationalError:
                conn.execute("PRAGMA journal_mode = DELETE")
            yield conn
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower():
                raise  # contention is not corruption; callers may retry safely
            raise CorruptStoreError(f"corrupt or unsupported store: {exc}") from exc
        except sqlite3.DatabaseError as exc:
            raise CorruptStoreError(f"corrupt or unsupported store: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    def ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            elif int(row[0]) == 1:
                self._migrate_v1_to_v2(conn)
            elif int(row[0]) != SCHEMA_VERSION:
                raise CorruptStoreError(
                    f"unsupported schema_version {row[0]} (expected {SCHEMA_VERSION})"
                )
            conn.commit()
        if self._fts_ok is None:
            self._probe_fts()

    def _migrate_v1_to_v2(self, conn: sqlite3.Connection) -> None:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(sources)").fetchall()}
        for name in ("stat_ino", "stat_mtime_ns", "stat_ctime_ns"):
            if name not in cols:
                conn.execute(f"ALTER TABLE sources ADD COLUMN {name} INTEGER")
        conn.execute(
            "INSERT OR IGNORE INTO blob_refs(digest, ref_id, relpath)"
            " SELECT digest, ref_id, relpath FROM blobs"
        )
        conn.execute(
            "INSERT INTO meta(key, value) VALUES('schema_version', ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(SCHEMA_VERSION),),
        )

    def _probe_fts(self) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS file_fts"
                    " USING fts5(relpath UNINDEXED, ref_id UNINDEXED, body)"
                )
                conn.commit()
            self._fts_ok = True
        except sqlite3.OperationalError:
            self._fts_ok = False  # platform sqlite without FTS5: scan fallback

    @property
    def fts_available(self) -> bool:
        if self._fts_ok is None:
            self.ensure_schema()
        return bool(self._fts_ok)

    def integrity_ok(self) -> bool:
        try:
            with self._connect() as conn:
                row = conn.execute("PRAGMA integrity_check").fetchone()
                return row is not None and row[0] == "ok"
        except (CorruptStoreError, sqlite3.DatabaseError):
            return False

    def _meta_get(self, conn: sqlite3.Connection, key: str, default: str) -> str:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def generation(self) -> int:
        return int(self._meta_get_conn("generation", "0"))

    def _meta_get_conn(self, key: str, default: str) -> str:
        with self._connect() as conn:
            return self._meta_get(conn, key, default)

    # -- index publication ----------------------------------------------
    def load_sources(self) -> dict[str, SourceRow]:
        self.ensure_schema()
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM sources ORDER BY relpath").fetchall()
        return {row["relpath"]: self._row_source(row) for row in rows}

    @staticmethod
    def _row_source(row: sqlite3.Row) -> SourceRow:
        return SourceRow(
            ref_id=row["ref_id"],
            workspace_id=row["workspace_id"],
            relpath=row["relpath"],
            kind=row["kind"],
            version_digest=row["version_digest"],
            encoding=row["encoding"],
            parser_name=row["parser_name"],
            parser_version=row["parser_version"],
            size=row["size"],
            generation=row["generation"],
            stat_ino=row["stat_ino"],
            stat_mtime_ns=row["stat_mtime_ns"],
            stat_ctime_ns=row["stat_ctime_ns"],
        )

    def publish_index(
        self,
        *,
        workspace_id: str,
        changed: list[ParsedSource],
        removed_relpaths: list[str],
        base_generation: int | None = None,
        _inject_failure: bool = False,
    ) -> int:
        """Atomically publish changed sources; returns the generation.

        No-op changes keep the current generation. Injected failure raises
        inside the transaction and rolls everything back. When
        `base_generation` is given, a concurrent publisher advancing the
        generation first causes `StaleGenerationError` instead of a silent
        stale overwrite (IDX-3); the caller retries from a fresh snapshot.
        """
        if not changed and not removed_relpaths:
            return self.generation()
        self.ensure_schema()
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                current = int(self._meta_get(conn, "generation", "0"))
                if base_generation is not None and current != base_generation:
                    raise StaleGenerationError(
                        f"generation advanced {base_generation} -> {current} during indexing"
                    )
                new_generation = current + 1
                # Drop relations owned by replaced/removed sources first, so a
                # republished symbol_id can never inherit stale relations.
                affected_refs: list[str] = []
                for relpath in [*removed_relpaths, *(s.relpath for s in changed)]:
                    row = conn.execute(
                        "SELECT ref_id FROM sources WHERE relpath=?", (relpath,)
                    ).fetchone()
                    if row:
                        affected_refs.append(row["ref_id"])
                for ref_id in affected_refs:
                    conn.execute(
                        "DELETE FROM relations WHERE from_id IN"
                        " (SELECT symbol_id FROM symbols WHERE ref_id=?)"
                        " OR to_id IN (SELECT symbol_id FROM symbols WHERE ref_id=?)"
                        " OR from_id LIKE ?",
                        (ref_id, ref_id, f"{ref_id}:%"),
                    )
                    if self._fts_ok:
                        conn.execute("DELETE FROM file_fts WHERE ref_id=?", (ref_id,))
                for relpath in removed_relpaths:
                    conn.execute("DELETE FROM sources WHERE relpath=?", (relpath,))
                for source in changed:
                    conn.execute("DELETE FROM sources WHERE relpath=?", (source.relpath,))
                    conn.execute(
                        "INSERT INTO sources(ref_id, workspace_id, relpath, kind,"
                        " version_digest, encoding, parser_name, parser_version, size,"
                        " stat_ino, stat_mtime_ns, stat_ctime_ns,"
                        " generation) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            source.ref_id,
                            workspace_id,
                            source.relpath,
                            source.kind,
                            source.version_digest,
                            source.encoding,
                            source.parser_name,
                            source.parser_version,
                            source.size,
                            source.stat_ino,
                            source.stat_mtime_ns,
                            source.stat_ctime_ns,
                            new_generation,
                        ),
                    )
                    if self._fts_ok:
                        conn.execute(
                            "INSERT INTO file_fts(relpath, ref_id, body) VALUES(?,?,?)",
                            (source.relpath, source.ref_id, source.body),
                        )
                    for symbol in source.symbols:
                        span = symbol.span
                        sig = symbol.signature_span
                        conn.execute(
                            "INSERT INTO symbols(symbol_id, ref_id, qualified_name, kind,"
                            " language, parser_version, span_start, span_end, line_start,"
                            " line_end, sig_start, sig_end, sig_line_start, sig_line_end,"
                            " generation) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                symbol.symbol_id,
                                symbol.ref_id,
                                symbol.qualified_name,
                                symbol.kind,
                                symbol.language,
                                symbol.parser_version,
                                span.start,
                                span.end,
                                span.line_start,
                                span.line_end,
                                sig.start if sig else None,
                                sig.end if sig else None,
                                sig.line_start if sig else None,
                                sig.line_end if sig else None,
                                new_generation,
                            ),
                        )
                    for relation in source.relations:
                        conn.execute(
                            "INSERT OR REPLACE INTO relations(from_id, to_name, to_id, kind,"
                            " confidence, provenance, generation) VALUES(?,?,?,?,?,?,?)",
                            (
                                relation.from_id,
                                relation.to_name,
                                relation.to_id,
                                relation.kind,
                                relation.confidence,
                                relation.provenance,
                                new_generation,
                            ),
                        )
                if _inject_failure:
                    raise RuntimeError("injected publish failure")
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES('generation', ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(new_generation),),
                )
                conn.commit()
                return new_generation
            except BaseException:
                conn.rollback()
                raise

    def load_snapshot(self) -> tuple[int, list[SourceRow], list[SymbolRecord], list[Relation]]:
        """One coherent read: generation + sources + symbols + relations."""
        self.ensure_schema()
        with self._connect() as conn:
            conn.execute("BEGIN")
            generation = int(self._meta_get(conn, "generation", "0"))
            sources = [self._row_source(r) for r in conn.execute("SELECT * FROM sources")]
            symbols: list[SymbolRecord] = []
            for r in conn.execute("SELECT * FROM symbols ORDER BY ref_id, span_start"):
                span = SourceSpan(
                    ref_id=r["ref_id"],
                    version_digest="",
                    start=r["span_start"],
                    end=r["span_end"],
                    line_start=r["line_start"],
                    line_end=r["line_end"],
                )
                sig = None
                if r["sig_start"] is not None:
                    sig = SourceSpan(
                        ref_id=r["ref_id"],
                        version_digest="",
                        start=r["sig_start"],
                        end=r["sig_end"],
                        line_start=r["sig_line_start"],
                        line_end=r["sig_line_end"],
                    )
                symbols.append(
                    SymbolRecord(
                        symbol_id=r["symbol_id"],
                        ref_id=r["ref_id"],
                        qualified_name=r["qualified_name"],
                        kind=r["kind"],
                        span=span,
                        language=r["language"],
                        parser_version=r["parser_version"],
                        signature_span=sig,
                    )
                )
            relations = [
                Relation(
                    from_id=r["from_id"],
                    to_name=r["to_name"],
                    to_id=r["to_id"],
                    kind=r["kind"],
                    confidence=r["confidence"],
                    provenance=r["provenance"],
                )
                for r in conn.execute("SELECT * FROM relations")
            ]
            conn.rollback()
        # spans in snapshot carry the source version separately via SourceRow
        by_ref = {s.ref_id: s.version_digest for s in sources}

        def fix(span: SourceSpan) -> SourceSpan:
            return SourceSpan(
                ref_id=span.ref_id,
                version_digest=by_ref.get(span.ref_id, ""),
                start=span.start,
                end=span.end,
                line_start=span.line_start,
                line_end=span.line_end,
            )

        symbols = [
            SymbolRecord(
                symbol_id=s.symbol_id,
                ref_id=s.ref_id,
                qualified_name=s.qualified_name,
                kind=s.kind,
                span=fix(s.span),
                language=s.language,
                parser_version=s.parser_version,
                signature_span=fix(s.signature_span) if s.signature_span else None,
            )
            for s in symbols
        ]
        return generation, sources, symbols, relations

    # -- FTS lexical retrieval ----------------------------------------------
    def fts_search_refs(self, terms: list[str], *, limit: int = 500) -> list[str] | None:
        """Ref ids whose indexed body matches any term (prefix), best bm25 first.

        Returns None when FTS5 is unavailable (caller falls back to scanning).
        Terms are restricted to FTS-safe tokens by construction at the call
        site; each term is sent as a quoted prefix query.
        """
        if not self.fts_available:
            return None
        parts = [f'body : "{t}"*' for t in terms]
        if not parts:
            return []
        query = " OR ".join(parts)
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT ref_id FROM file_fts WHERE file_fts MATCH ?"
                    " ORDER BY bm25(file_fts) LIMIT ?",
                    (query, limit),
                ).fetchall()
        except sqlite3.OperationalError:
            return None  # malformed query against this build: scan fallback
        return [str(r[0]) for r in rows]

    # -- blobs ------------------------------------------------------------
    def blob_path(self, digest: str) -> Path:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"invalid blob digest: {digest!r}")
        return self.blobs_dir / digest[:2] / digest

    def blob_associations(self, digest: str) -> list[tuple[str, str]]:
        """All (ref_id, relpath) identities a tracked digest is bound to."""
        self.ensure_schema()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ref_id, relpath FROM blob_refs WHERE digest=? ORDER BY ref_id",
                (digest,),
            ).fetchall()
        return [(str(r["ref_id"]), str(r["relpath"])) for r in rows]

    def blob_associated_relpath(self, digest: str, ref_id: str) -> str | None:
        """Relpath bound to (digest, ref_id), or None when unassociated."""
        self.ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT relpath FROM blob_refs WHERE digest=? AND ref_id=?",
                (digest, ref_id),
            ).fetchone()
        return str(row["relpath"]) if row else None

    def blob_row(self, digest: str) -> tuple[str, str, float] | None:
        """(ref_id, relpath, expires_at) for a tracked blob, else None."""
        self.ensure_schema()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT ref_id, relpath, expires_at FROM blobs WHERE digest=?", (digest,)
            ).fetchone()
        if row is None:
            return None
        return str(row["ref_id"]), str(row["relpath"]), float(row["expires_at"])

    def put_blob(self, data: bytes, *, ref_id: str, relpath: str, expires_at: float) -> str:
        digest = hashlib.sha256(data).hexdigest()
        self.ensure_schema()
        target = self.blob_path(digest)
        for component in (self.state_dir, self.blobs_dir, target.parent):
            if component.is_symlink():
                raise CorruptStoreError(f"symlinked state path refused: {component}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            raise CorruptStoreError(f"symlinked blob path refused: {target}")
        if not target.exists():
            import tempfile

            fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
            tmp = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.chmod(tmp, 0o600)
                if hashlib.sha256(tmp.read_bytes()).hexdigest() != digest:
                    raise CorruptStoreError("blob digest verification failed during write")
                os.replace(tmp, target)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO blobs(digest, ref_id, relpath, size, created_at,"
                " expires_at) VALUES(?,?,?,?,?,?)",
                (digest, ref_id, relpath, len(data), time.time(), expires_at),
            )
            conn.execute(
                "INSERT OR IGNORE INTO blob_refs(digest, ref_id, relpath) VALUES(?,?,?)",
                (digest, ref_id, relpath),
            )
            conn.commit()
        return digest

    def get_blob(self, digest: str) -> bytes | None:
        try:
            path = self.blob_path(digest)
        except ValueError:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(path, flags)
        except OSError:
            return None
        try:
            with os.fdopen(fd, "rb") as handle:
                data = handle.read()
        except OSError:
            return None
        if hashlib.sha256(data).hexdigest() != digest:
            return None
        return data

    def blob_expires_at(self, digest: str) -> float | None:
        self.ensure_schema()
        with self._connect() as conn:
            row = conn.execute("SELECT expires_at FROM blobs WHERE digest=?", (digest,)).fetchone()
        return float(row[0]) if row else None

    def list_blobs(self) -> list[tuple[str, float]]:
        self.ensure_schema()
        with self._connect() as conn:
            rows = conn.execute("SELECT digest, expires_at FROM blobs").fetchall()
        return [(r["digest"], float(r["expires_at"])) for r in rows]

    # -- checkpoints --------------------------------------------------------
    def save_checkpoint(self, checkpoint: Checkpoint) -> int:
        self.ensure_schema()
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                cursor = conn.execute(
                    "INSERT INTO checkpoints(task_id, objective, constraints_json,"
                    " decisions_json, changed_refs_json, pending_json, failures_json,"
                    " next_step, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        checkpoint.task_id,
                        checkpoint.objective,
                        json.dumps(list(checkpoint.constraints)),
                        json.dumps(list(checkpoint.decisions)),
                        json.dumps([list(pair) for pair in checkpoint.changed_refs]),
                        json.dumps(list(checkpoint.pending)),
                        json.dumps(list(checkpoint.failures)),
                        checkpoint.next_step,
                        checkpoint.created_at,
                    ),
                )
                assert cursor.lastrowid is not None
                seq = int(cursor.lastrowid)
                conn.execute(
                    "UPDATE checkpoints SET superseded_by=? WHERE task_id=?"
                    " AND seq<? AND superseded_by IS NULL",
                    (seq, checkpoint.task_id, seq),
                )
                conn.commit()
                return seq
            except BaseException:
                conn.rollback()
                raise

    def _row_checkpoint(self, row: sqlite3.Row) -> Checkpoint:
        return Checkpoint(
            task_id=row["task_id"],
            seq=int(row["seq"]),
            objective=row["objective"],
            constraints=tuple(json.loads(row["constraints_json"])),
            decisions=tuple(json.loads(row["decisions_json"])),
            changed_refs=tuple((str(a), str(b)) for a, b in json.loads(row["changed_refs_json"])),
            pending=tuple(json.loads(row["pending_json"])),
            failures=tuple(json.loads(row["failures_json"])),
            next_step=row["next_step"],
            created_at=float(row["created_at"]),
            superseded_by=int(row["superseded_by"]) if row["superseded_by"] is not None else None,
        )

    def latest_checkpoint(self, task_id: str | None) -> Checkpoint | None:
        self.ensure_schema()
        with self._connect() as conn:
            if task_id is None:
                row = conn.execute(
                    "SELECT * FROM checkpoints WHERE superseded_by IS NULL"
                    " ORDER BY seq DESC LIMIT 1"
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM checkpoints WHERE task_id=? AND superseded_by IS NULL"
                    " ORDER BY seq DESC LIMIT 1",
                    (task_id,),
                ).fetchone()
        return self._row_checkpoint(row) if row else None

    # -- retention / usage / capabilities ----------------------------------
    def purge_expired(self, *, now: float, checkpoint_cutoff: float) -> dict[str, int]:
        self.ensure_schema()
        counts = {"blobs": 0, "checkpoints": 0}
        with self._connect() as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                rows = conn.execute(
                    "SELECT digest FROM blobs WHERE expires_at<?", (now,)
                ).fetchall()
                for row in rows:
                    try:
                        path = self.blob_path(row["digest"])
                    except ValueError:
                        continue  # tampered row: never unlink outside blobs dir
                    if path.exists() and not path.is_symlink():
                        path.unlink()
                    counts["blobs"] += 1
                conn.execute(
                    "DELETE FROM blob_refs WHERE digest IN"
                    " (SELECT digest FROM blobs WHERE expires_at<?)",
                    (now,),
                )
                conn.execute("DELETE FROM blobs WHERE expires_at<?", (now,))
                cur = conn.execute(
                    "DELETE FROM checkpoints WHERE created_at<?", (checkpoint_cutoff,)
                )
                counts["checkpoints"] = int(cur.rowcount)
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        return counts

    def record_usage(self, payload: dict[str, object]) -> None:
        self.ensure_schema()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO usage_events(payload_json, recorded_at) VALUES(?,?)",
                (json.dumps(payload, sort_keys=True), time.time()),
            )
            conn.commit()

    def upsert_capability(
        self, *, harness: str, version: str, surface: str, operation: str, state: str, evidence: str
    ) -> None:
        self.ensure_schema()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO capabilities(harness, version, surface, operation,"
                " state, evidence) VALUES(?,?,?,?,?,?)",
                (harness, version, surface, operation, state, evidence),
            )
            conn.commit()

    def list_capabilities(self) -> list[dict[str, str]]:
        self.ensure_schema()
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM capabilities ORDER BY harness, operation").fetchall()
        return [dict(row) for row in rows]

    def clear_all(self) -> None:
        """Remove only this store's own state directory contents.

        Refuses symlinked state directories and never descends into symlinked
        subdirectories, so a planted symlink cannot redirect deletion outside
        the workspace (ARCH §10).
        """
        state = self.db_path.parent
        if state.is_symlink():
            raise CorruptStoreError(f"symlinked state directory refused: {state}")
        if not state.exists():
            return
        for dirpath, dirnames, filenames in os.walk(state, followlinks=False):
            for name in filenames:
                path = Path(dirpath) / name
                path.unlink()  # unlinking a symlink removes the link, not its target
            for name in list(dirnames):
                link = Path(dirpath) / name
                if link.is_symlink():
                    link.unlink()
                    dirnames.remove(name)
        for dirpath, dirnames, _filenames in os.walk(state, topdown=False):
            _ = dirnames
            if Path(dirpath) != state:
                Path(dirpath).rmdir()
        state.rmdir()
