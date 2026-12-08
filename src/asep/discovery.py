"""Authorized scoped discovery (ARCH §4).

Deterministic traversal respecting ignore rules, size limits, and symlink /
special-file policy. `.gitignore` is a convenience filter, never a security
policy: authorization (`AuthorizationPolicy`) is consulted separately and a
denied path is never read. Stable reads return bytes whose identity was
verified before and after reading; concurrent modification retries boundedly.
"""

from __future__ import annotations

import fnmatch
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from asep.core.information import AuthorizationPolicy, Decision, content_digest

DEFAULT_EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".asep",
        ".hypothesis",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "target",
        "vendor",
        "venv",
    }
)

DEFAULT_MAX_FILE_BYTES = 1_048_576
DEFAULT_MAX_FILES = 10_000
DEFAULT_MAX_TOTAL_BYTES = 64 * 1024 * 1024


class UnstableFileError(OSError):
    """File kept changing across bounded stable-read attempts."""


@dataclass(frozen=True)
class DiscoveredFile:
    relpath: str
    path: Path
    size: int
    digest: str
    encoding: str  # utf-8 | bytes
    data: bytes


@dataclass(frozen=True)
class Skipped:
    relpath: str
    # denied | symlink | special | too-large | unreadable | unstable |
    # default-excluded | limit
    reason: str


@dataclass(frozen=True)
class DiscoveryResult:
    files: tuple[DiscoveredFile, ...] = ()
    skipped: tuple[Skipped, ...] = ()
    diagnostics: tuple[str, ...] = ()


def _stat_key(path: Path) -> tuple[int, int, int]:
    st = path.stat()
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _read_once_nofollow(path: Path) -> tuple[bytes, tuple[int, int, int]]:
    """Open without following a final-component symlink; return (bytes, key)."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"not a regular file: {path}")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            data = handle.read()
        return data, (st.st_ino, st.st_size, st.st_mtime_ns)
    finally:
        if fd >= 0:
            os.close(fd)


def read_stable_bytes(path: Path, *, _after_read: Callable[[], None] | None = None) -> bytes:
    """Read bytes and verify identity around the read; retry on change.

    The final component is opened with O_NOFOLLOW where available, and the
    opened file's identity must match the path identity before and after the
    read (guards swap-to-symlink between listing and reading).
    """
    attempts = 4
    for _ in range(attempts):
        before = _stat_key(path)
        data, opened_key = _read_once_nofollow(path)
        if _after_read is not None:
            _after_read()
        after = _stat_key(path)
        if before == after == opened_key:
            return data
    raise UnstableFileError(f"file kept changing during read: {path}")


@dataclass(frozen=True)
class _IgnorePattern:
    base: str  # posix relpath of containing dir, "" for root
    pattern: str
    negated: bool
    dir_only: bool
    anchored: bool

    def matches(self, relpath: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        if self.base:
            if not (relpath == self.base or relpath.startswith(self.base + "/")):
                return False
            rel = relpath[len(self.base) + 1 :] if relpath != self.base else ""
            if not rel:
                return False
        else:
            rel = relpath
        pat = self.pattern
        if self.anchored or "/" in pat:
            return fnmatch.fnmatchcase(rel, pat) or fnmatch.fnmatchcase(rel, pat + "/*")
        basename = rel.rsplit("/", 1)[-1]
        return fnmatch.fnmatchcase(basename, pat) or any(
            fnmatch.fnmatchcase(part, pat) for part in rel.split("/")
        )


def _load_ignore_file(path: Path, base: str, diagnostics: list[str]) -> list[_IgnorePattern]:
    patterns: list[_IgnorePattern] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        diagnostics.append(f"unreadable ignore file: {path}")
        return patterns
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        if negated or line.startswith("\\!") or line.startswith("\\#"):
            line = line[1:]
        if line.count("[") != line.count("]"):
            diagnostics.append(f"malformed ignore pattern in {path}: {raw!r}")
            continue
        dir_only = line.endswith("/")
        pat = line.rstrip("/")
        anchored = pat.startswith("/")
        pat = pat.lstrip("/")
        if not pat:
            continue
        patterns.append(
            _IgnorePattern(
                base=base, pattern=pat, negated=negated, dir_only=dir_only, anchored=anchored
            )
        )
    return patterns


def _is_ignored(patterns: list[_IgnorePattern], relpath: str, is_dir: bool) -> bool:
    decision = False
    for pattern in patterns:
        if pattern.matches(relpath, is_dir):
            decision = not pattern.negated
    return decision


def detect_encoding(data: bytes) -> str:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "bytes"
    return "utf-8"


def discover(
    root: Path,
    policy: AuthorizationPolicy,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_files: int = DEFAULT_MAX_FILES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    _after_listing: Callable[[list[Path]], None] | None = None,
) -> DiscoveryResult:
    """List authorized regular files under `root` with stable byte snapshots."""
    resolved_root = root.resolve()
    skipped: list[Skipped] = []
    diagnostics: list[str] = []
    candidates: list[tuple[Path, str]] = []

    def walk(directory: Path, rel_dir: str, patterns: list[_IgnorePattern]) -> None:
        local_patterns = list(patterns)
        ignore_file = directory / ".gitignore"
        if ignore_file.is_file() and not ignore_file.is_symlink():
            local_patterns = local_patterns + _load_ignore_file(ignore_file, rel_dir, diagnostics)
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            diagnostics.append(f"unreadable directory {rel_dir or '.'}: {exc}")
            return
        for entry in entries:
            relpath = entry.name if not rel_dir else f"{rel_dir}/{entry.name}"
            name = entry.name
            if entry.is_symlink():
                skipped.append(Skipped(relpath=relpath, reason="symlink"))
                continue
            try:
                is_dir = stat.S_ISDIR(entry.lstat().st_mode)
            except OSError:
                skipped.append(Skipped(relpath=relpath, reason="unreadable"))
                continue
            if is_dir:
                if name in DEFAULT_EXCLUDED_DIRS:
                    skipped.append(Skipped(relpath=relpath, reason="default-excluded"))
                    continue
                if _is_ignored(local_patterns, relpath, is_dir=True):
                    continue
                walk(entry, relpath, local_patterns)
                continue
            if _is_ignored(local_patterns, relpath, is_dir=False):
                continue
            candidates.append((entry, relpath))

    walk(resolved_root, "", [])
    if _after_listing is not None:
        _after_listing([path for path, _ in candidates])

    files: list[DiscoveredFile] = []
    total_bytes = 0
    for path, relpath in candidates:
        if len(files) >= max_files:
            skipped.append(Skipped(relpath=relpath, reason="limit"))
            diagnostics.append(f"max_files={max_files} reached; further files skipped")
            break
        if policy.decide_relpath(relpath) is not Decision.ALLOW:
            skipped.append(Skipped(relpath=relpath, reason="denied"))
            continue
        try:
            path.resolve(strict=False).relative_to(resolved_root)
        except ValueError:
            skipped.append(Skipped(relpath=relpath, reason="denied"))
            continue
        try:
            kind = path.lstat().st_mode
        except OSError:
            skipped.append(Skipped(relpath=relpath, reason="unreadable"))
            continue
        if not stat.S_ISREG(kind):
            skipped.append(Skipped(relpath=relpath, reason="special"))
            continue
        size = path.stat().st_size
        if size > max_file_bytes:
            skipped.append(Skipped(relpath=relpath, reason="too-large"))
            continue
        if total_bytes + size > max_total_bytes:
            skipped.append(Skipped(relpath=relpath, reason="limit"))
            diagnostics.append(f"max_total_bytes={max_total_bytes} reached at {relpath}")
            break
        try:
            data = read_stable_bytes(path)
        except UnstableFileError:
            skipped.append(Skipped(relpath=relpath, reason="unstable"))
            continue
        except OSError:
            skipped.append(Skipped(relpath=relpath, reason="unreadable"))
            continue
        total_bytes += len(data)
        files.append(
            DiscoveredFile(
                relpath=relpath,
                path=path,
                size=len(data),
                digest=content_digest(data),
                encoding=detect_encoding(data),
                data=data,
            )
        )
    files.sort(key=lambda f: f.relpath)
    skipped.sort(key=lambda s: s.relpath)
    return DiscoveryResult(
        files=tuple(files), skipped=tuple(skipped), diagnostics=tuple(diagnostics)
    )
