"""Project-scoped installer lifecycle and doctor probes (ARCH §9.1).

Dry-run first-class, idempotent, conflict-safe. Only ASEP-owned entries are
created, updated, or removed; unrelated user configuration is preserved.
Backups of affected config files live under `<workspace>/.asep/backups/`.
No global configuration is ever edited.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

HARNESSES = ("opencode", "claude-code", "codex", "antigravity")
_BINARIES: dict[str, tuple[str, ...]] = {
    "opencode": ("opencode",),
    "claude-code": ("claude",),
    "codex": ("codex",),
    "antigravity": ("antigravity", "agy"),
}

# Capability records grounded in official docs checked 2026-12-08 and local
# probes. `fixture` = tested against fixture payloads in this repo's suite;
# `live` = exercised against the installed runtime without a model call.
CAPABILITIES: dict[str, list[dict[str, str]]] = {
    "opencode": [
        {"operation": "invoke_cli", "surface": "cli", "state": "documented"},
        {"operation": "mcp_call", "surface": "mcp", "state": "fixture-verified"},
        {
            "operation": "replace_tool_result",
            "surface": "v2-tool-hook-execute.after",
            "state": "fixture-verified",
        },
        {
            "operation": "before_compaction",
            "surface": "v2-session-hook-context",
            "state": "disabled",
        },
        {
            "operation": "add_context",
            "surface": "v2-session-hook-context",
            "state": "disabled",
        },
    ],
    "claude-code": [
        {"operation": "invoke_cli", "surface": "cli", "state": "documented"},
        {"operation": "mcp_call", "surface": "mcp", "state": "fixture-verified"},
        {
            "operation": "replace_tool_result",
            "surface": "PostToolUse(updatedToolOutput)",
            "state": "fixture-verified",
        },
        {
            "operation": "add_context",
            "surface": "SessionStart(additionalContext)",
            "state": "disabled",
        },
        {"operation": "before_compaction", "surface": "PreCompact", "state": "documented"},
    ],
    "codex": [
        {"operation": "invoke_cli", "surface": "cli", "state": "documented"},
        {"operation": "mcp_call", "surface": "mcp", "state": "fixture-verified"},
        {"operation": "replace_tool_result", "surface": "PostToolUse", "state": "unsupported"},
        {
            "operation": "add_context",
            "surface": "SessionStart(additionalContext)",
            "state": "disabled",
        },
        {"operation": "before_compaction", "surface": "PreCompact", "state": "documented"},
    ],
    "antigravity": [
        {"operation": "invoke_cli", "surface": "cli", "state": "documented"},
        {"operation": "mcp_call", "surface": "mcp", "state": "fixture-verified"},
        {"operation": "replace_tool_result", "surface": "PostToolUse", "state": "unsupported"},
        {
            "operation": "add_context",
            "surface": "SessionStart(injectSteps)",
            "state": "unsupported",
        },
    ],
}


class InstallConflictError(RuntimeError):
    pass


@dataclass
class InstallResult:
    harness: str
    action: str  # install | uninstall | dry-run
    changed: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    manifest: str | None = None
    dry_run: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "harness": self.harness,
            "action": self.action,
            "changed": self.changed,
            "conflicts": self.conflicts,
            "manifest": self.manifest,
            "dry_run": self.dry_run,
        }


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _assert_no_symlink(workspace: Path, target: Path) -> None:
    """Refuse writes through any symlinked component at or below workspace."""
    probe = target
    while True:
        if probe.is_symlink():
            raise InstallConflictError(f"refusing to follow symlinked path: {probe}")
        if probe == workspace or probe.parent == probe:
            break
        probe = probe.parent


def _open_parent_dirs(workspace: Path, parts: list[str], *, create: bool) -> int:
    """Dirfd for parts[:-1] under workspace, O_NOFOLLOW per component."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(workspace, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        for part in parts[:-1]:
            try:
                next_fd = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, 0o755, dir_fd=fd)
                next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
    except BaseException:
        os.close(fd)
        raise
    return fd


def _contained_write(workspace: Path, rel: str, data: bytes, *, mode: int = 0o644) -> None:
    """Write rel under workspace without following any symlink component."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise InstallConflictError(f"unsafe install path: {rel}")
    try:
        parent_fd = _open_parent_dirs(workspace, parts, create=True)
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(parts[-1], flags, mode, dir_fd=parent_fd)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        finally:
            os.close(parent_fd)
    except OSError as exc:
        raise InstallConflictError(f"contained write refused for {rel}: {exc}") from exc


def _contained_read(workspace: Path, rel: str) -> bytes | None:
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    try:
        parent_fd = _open_parent_dirs(workspace, parts, create=False)
        try:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(parts[-1], flags, dir_fd=parent_fd)
            with os.fdopen(fd, "rb") as handle:
                return handle.read()
        finally:
            os.close(parent_fd)
    except OSError:
        return None


def _contained_rmdir_if_empty(workspace: Path, rel: str) -> None:
    """rmdir rel (single name) via its parent dirfd, only when empty.

    A symlinked dir is left in place: rmdir is never attempted through a
    link, and the parent fd walk itself refuses symlinked components.
    """
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if len(parts) < 2 or ".." in parts:
        return
    try:
        parent_fd = _open_parent_dirs(workspace, parts, create=False)
    except OSError:
        return
    try:
        try:
            st = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            return
        child_fd = os.open(
            parts[-1],
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0),
            dir_fd=parent_fd,
        )
        try:
            if os.listdir(child_fd):
                return
        finally:
            os.close(child_fd)
        os.rmdir(parts[-1], dir_fd=parent_fd)
    except OSError:
        return
    finally:
        os.close(parent_fd)


def _contained_unlink(workspace: Path, rel: str) -> None:
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise InstallConflictError(f"unsafe install path: {rel}")
    try:
        parent_fd = _open_parent_dirs(workspace, parts, create=False)
        try:
            os.unlink(parts[-1], dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise InstallConflictError(f"contained unlink refused for {rel}: {exc}") from exc


def _manifest_path(workspace: Path, harness: str) -> Path:
    return workspace / ".asep" / f"install-manifest-{harness}.json"


def _load_manifest(workspace: Path, harness: str) -> dict[str, Any] | None:
    path = _manifest_path(workspace, harness)
    raw = _contained_read(workspace, path.relative_to(workspace).as_posix())
    if raw is None:
        return None
    try:
        data: Any = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _save_manifest(workspace: Path, harness: str, manifest: dict[str, Any]) -> Path:
    path = _manifest_path(workspace, harness)
    rel = path.relative_to(workspace).as_posix()
    _contained_write(
        workspace,
        rel,
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        mode=0o600,
    )
    return path


def _backup(workspace: Path, harness: str, target: Path) -> str | None:
    if not target.exists() or target.is_symlink():
        return None
    rel_target = target.relative_to(workspace).as_posix()
    data = _contained_read(workspace, rel_target)
    if data is None:
        return None
    name = f"{harness}-{target.name}.{_sha(data)[:8]}.bak"
    dest_rel = f".asep/backups/{name}"
    _assert_no_symlink(workspace, workspace / ".asep" / "backups")
    if _contained_read(workspace, dest_rel) is None:
        _contained_write(workspace, dest_rel, data, mode=0o600)
    return dest_rel


def _bridge_source() -> bytes:
    try:
        resource = resources.files("asep._bridges") / "opencode" / "index.ts"
        if resource.is_file():
            return resource.read_bytes()
    except (FileNotFoundError, ModuleNotFoundError, TypeError):
        pass
    repo_bridge = Path(__file__).resolve().parents[2] / "bridges" / "opencode" / "index.ts"
    return repo_bridge.read_bytes()


def _hook_command(module_args: list[str]) -> dict[str, Any]:
    return {
        "type": "command",
        "command": "python3",
        "args": ["-m", "asep", *module_args],
        "timeout": 5,
    }


# -- OpenCode ------------------------------------------------------------------


def _install_opencode(workspace: Path, *, dry_run: bool, force: bool) -> InstallResult:
    bridge = _bridge_source()
    dest = workspace / ".opencode" / "plugins" / "asep" / "index.ts"
    rel = dest.relative_to(workspace).as_posix()
    manifest = _load_manifest(workspace, "opencode") or {}
    owned = {entry.get("path"): entry for entry in manifest.get("owned_files", [])}
    result = InstallResult(
        harness="opencode", action="dry-run" if dry_run else "install", dry_run=dry_run
    )
    if dest.exists():
        current = _contained_read(workspace, rel)
        if current is None:
            result.conflicts.append(f"refusing to read through symlinked path: {rel}")
            return result
        if current == bridge:
            result.changed = []
            manifest_rel = _manifest_path(workspace, "opencode").relative_to(workspace).as_posix()
            result.manifest = manifest_rel
            if not dry_run and _load_manifest(workspace, "opencode") is None:
                _save_manifest(
                    workspace,
                    "opencode",
                    {
                        "version": 1,
                        "harness": "opencode",
                        "owned_files": [{"path": rel, "sha256": _sha(bridge), "backup": None}],
                    },
                )
            return result
        entry = owned.get(rel)
        if (entry is None or entry.get("sha256") != _sha(current)) and not force:
            result.conflicts.append(f"refusing to overwrite unowned file: {rel}")
            return result
    if dry_run:
        result.changed = [rel]
        return result
    try:
        _assert_no_symlink(workspace, dest)
        backup = _backup(workspace, "opencode", dest) if dest.exists() else None
        _contained_write(workspace, rel, bridge)
    except InstallConflictError as exc:
        result.conflicts.append(str(exc))
        return result
    new_manifest = {
        "version": 1,
        "harness": "opencode",
        "owned_files": [{"path": rel, "sha256": _sha(bridge), "backup": backup}],
    }
    path = _save_manifest(workspace, "opencode", new_manifest)
    result.changed = [rel]
    result.manifest = path.relative_to(workspace).as_posix()
    return result


def _uninstall_opencode(workspace: Path, *, dry_run: bool) -> InstallResult:
    dest = workspace / ".opencode" / "plugins" / "asep" / "index.ts"
    rel = dest.relative_to(workspace).as_posix()
    manifest = _load_manifest(workspace, "opencode")
    result = InstallResult(
        harness="opencode", action="dry-run" if dry_run else "uninstall", dry_run=dry_run
    )
    if manifest is None:
        result.conflicts.append("not installed (no manifest)")
        return result
    owned = {e.get("path"): e for e in manifest.get("owned_files", [])}
    if dest.exists():
        current = _contained_read(workspace, rel)
        entry = owned.get(rel)
        if current is None or entry is None or entry.get("sha256") != _sha(current):
            result.conflicts.append(f"owned file changed by user; refusing to remove: {rel}")
            return result
        result.changed = [rel]
    if dry_run:
        return result
    try:
        if dest.exists():
            _contained_unlink(workspace, rel)
    except InstallConflictError as exc:
        result.conflicts.append(str(exc))
        return result
    _contained_rmdir_if_empty(workspace, dest.parent.relative_to(workspace).as_posix())
    _contained_unlink(
        workspace, _manifest_path(workspace, "opencode").relative_to(workspace).as_posix()
    )
    result.manifest = None
    return result


# -- JSON config harnesses ------------------------------------------------------


def _claude_entry() -> dict[str, Any]:
    return {
        "PostToolUse": [
            {
                "matcher": "Bash",
                "hooks": [
                    _hook_command(["hook", "--harness", "claude-code", "--event", "PostToolUse"])
                ],
            }
        ],
        "SessionStart": [
            {
                "matcher": "startup|resume|clear|compact",
                "hooks": [
                    _hook_command(["hook", "--harness", "claude-code", "--event", "SessionStart"])
                ],
            }
        ],
    }


def _codex_entries() -> dict[str, Any]:
    return {
        "SessionStart": [
            {
                "matcher": "startup|resume|compact|clear|fork",
                "hooks": [
                    {
                        **_hook_command(["hook", "--harness", "codex", "--event", "SessionStart"]),
                        "statusMessage": "Loading ASEP checkpoint",
                        "additionalContextLimit": 2000,
                    }
                ],
            }
        ],
        "PostToolUse": [
            {
                "matcher": "Bash",
                "hooks": [_hook_command(["hook", "--harness", "codex", "--event", "PostToolUse"])],
            }
        ],
    }


def _antigravity_entry() -> dict[str, Any]:
    return {
        "SessionStart": [
            _hook_command(["hook", "--harness", "antigravity", "--event", "SessionStart"])
        ],
        "PostToolUse": [
            {
                "matcher": "run_command",
                "hooks": [
                    _hook_command(["hook", "--harness", "antigravity", "--event", "PostToolUse"])
                ],
            }
        ],
    }


def _contains_entry(entries: list[Any], entry: Any) -> bool:
    return any(item == entry for item in entries)


def _install_json(workspace: Path, harness: str, *, dry_run: bool, force: bool) -> InstallResult:
    if harness == "claude-code":
        target = workspace / ".claude" / "settings.json"
        rel = target.relative_to(workspace).as_posix()
        entry = _claude_entry()
    elif harness == "codex":
        target = workspace / ".codex" / "hooks.json"
        rel = target.relative_to(workspace).as_posix()
        entry = _codex_entries()
    elif harness == "antigravity":
        target = workspace / ".agents" / "hooks.json"
        rel = target.relative_to(workspace).as_posix()
        entry = _antigravity_entry()
    else:  # pragma: no cover
        raise InstallConflictError(f"unknown harness {harness}")

    result = InstallResult(
        harness=harness, action="dry-run" if dry_run else "install", dry_run=dry_run
    )
    existed = target.exists()
    config: dict[str, Any] = {}
    if existed:
        raw = _contained_read(workspace, rel)
        if raw is None:
            result.conflicts.append(f"refusing to read through symlinked path: {rel}")
            return result
        try:
            config = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            result.conflicts.append(f"invalid JSON in {rel} ({exc}); refusing to modify")
            return result
        if not isinstance(config, dict):
            result.conflicts.append(f"{rel} is not a JSON object; refusing to modify")
            return result

    def apply(cfg: dict[str, Any]) -> bool:
        changed = False
        if harness == "claude-code":
            hooks = cfg.setdefault("hooks", {})
            if not isinstance(hooks, dict):
                raise InstallConflictError("hooks is not an object")
            for event, groups in entry.items():
                current = hooks.setdefault(event, [])
                if not isinstance(current, list):
                    raise InstallConflictError(f"hooks.{event} is not a list")
                for group in groups:
                    if not _contains_entry(current, group):
                        current.append(group)
                        changed = True
        elif harness == "codex":
            hooks = cfg.setdefault("hooks", {})
            cfg.setdefault("description", "ASEP hooks (project-scoped)")
            if not isinstance(hooks, dict):
                raise InstallConflictError("hooks is not an object")
            for event, groups in entry.items():
                current = hooks.setdefault(event, [])
                if not isinstance(current, list):
                    raise InstallConflictError(f"hooks.{event} is not a list")
                for group in groups:
                    if not _contains_entry(current, group):
                        current.append(group)
                        changed = True
        else:  # antigravity: top-level hook name "asep"
            current_hook = cfg.get("asep")
            if current_hook is None:
                cfg["asep"] = entry
                changed = True
            elif current_hook != entry:
                prior = _load_manifest(workspace, "antigravity") or {}
                owned_entries = [rec.get("owned_entry") for rec in prior.get("modified_files", [])]
                if current_hook not in owned_entries and not force:
                    raise InstallConflictError(
                        "unowned 'asep' hook entry exists in hooks.json; refusing to merge"
                    )
                if _contains_entry([current_hook], entry):
                    changed = False
                else:
                    # merge per-event lists under our own hook name only
                    if isinstance(current_hook, dict):
                        for event, groups in entry.items():
                            existing = current_hook.setdefault(event, [])
                            if isinstance(existing, list):
                                for group in groups:
                                    if not _contains_entry(existing, group):
                                        existing.append(group)
                                        changed = True
                    else:
                        raise InstallConflictError("hooks.json 'asep' entry is not an object")
        return changed

    try:
        changed = apply(config)
    except InstallConflictError as exc:
        result.conflicts.append(str(exc))
        return result
    if not changed:
        result.changed = []
        return result
    result.changed = [rel]
    if dry_run:
        return result
    try:
        _assert_no_symlink(workspace, target)
        backup = _backup(workspace, harness, target) if existed else None
        payload = (json.dumps(config, indent=2) + "\n").encode("utf-8")
        _contained_write(workspace, rel, payload)
    except InstallConflictError as exc:
        result.conflicts.append(str(exc))
        return result
    manifest = {
        "version": 1,
        "harness": harness,
        "modified_files": [
            {
                "path": rel,
                "sha256_after": _sha(payload),
                "backup": backup,
                "created": not existed,
                "owned_entry": entry,
            }
        ],
    }
    path = _save_manifest(workspace, harness, manifest)
    result.manifest = path.relative_to(workspace).as_posix()
    return result


def _entry_present(config: dict[str, Any], harness: str, entry: Any) -> bool:
    """True when every ASEP-owned group is still present exactly as installed."""
    if not isinstance(entry, dict):
        return False
    if harness == "antigravity":
        current = config.get("asep")
        if not isinstance(current, dict):
            return False
        return all(
            isinstance(current.get(event), list)
            and all(group in current[event] for group in groups)
            for event, groups in entry.items()
        )
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return False
    return all(
        isinstance(hooks.get(event), list) and all(group in hooks[event] for group in groups)
        for event, groups in entry.items()
    )


def _remove_entry(config: dict[str, Any], harness: str, entry: Any) -> None:
    if harness in ("claude-code", "codex"):
        hooks = config.get("hooks", {})
        if isinstance(hooks, dict):
            for event, owned_groups in entry.items():
                current = hooks.get(event, [])
                if isinstance(current, list):
                    hooks[event] = [g for g in current if g not in owned_groups]
    elif harness == "antigravity":
        current = config.get("asep")
        if isinstance(current, dict):
            for event, owned_groups in entry.items():
                existing = current.get(event, [])
                if isinstance(existing, list):
                    current[event] = [g for g in existing if g not in owned_groups]
            if all(not v for v in current.values()):
                config.pop("asep", None)


def _uninstall_json(workspace: Path, harness: str, *, dry_run: bool) -> InstallResult:
    manifest = _load_manifest(workspace, harness)
    result = InstallResult(
        harness=harness, action="dry-run" if dry_run else "uninstall", dry_run=dry_run
    )
    if manifest is None:
        result.conflicts.append("not installed (no manifest)")
        return result
    for record in manifest.get("modified_files", []):
        target = workspace / record["path"]
        rel = record["path"]
        if not target.exists():
            continue
        raw = _contained_read(workspace, rel)
        if raw is None:
            result.conflicts.append(f"refusing to read through symlinked path: {rel}")
            continue
        try:
            config = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            result.conflicts.append(f"cannot parse {rel}; leaving it untouched")
            continue
        if not isinstance(config, dict):
            result.conflicts.append(f"{rel} is not an object; leaving it untouched")
            continue
        if not _entry_present(config, harness, record.get("owned_entry")):
            result.conflicts.append(
                f"owned entry in {rel} was modified or removed; leaving file untouched"
            )
            continue
        _remove_entry(config, harness, record.get("owned_entry"))
        result.changed.append(rel)
        if dry_run:
            continue
        # drop now-empty hook containers we may have created
        hooks = config.get("hooks")
        if isinstance(hooks, dict):
            for event in list(hooks):
                if hooks[event] == []:
                    hooks.pop(event)
            if not hooks:
                config.pop("hooks", None)
        only_residue = set(config) <= {"description", "hooks"} and not config.get("hooks")
        try:
            if record.get("created") and (not config or only_residue):
                _contained_unlink(workspace, rel)
            else:
                _contained_write(
                    workspace,
                    rel,
                    (json.dumps(config, indent=2) + "\n").encode("utf-8"),
                )
        except InstallConflictError as exc:
            result.conflicts.append(str(exc))
    if not dry_run and not result.conflicts:
        mrel = _manifest_path(workspace, harness).relative_to(workspace).as_posix()
        _contained_unlink(workspace, mrel)
    return result


def install_harness(
    workspace: Path, harness: str, *, dry_run: bool = False, force: bool = False
) -> InstallResult:
    workspace = workspace.resolve()
    if harness not in HARNESSES:
        raise InstallConflictError(f"unknown harness {harness!r}")
    if harness == "opencode":
        return _install_opencode(workspace, dry_run=dry_run, force=force)
    return _install_json(workspace, harness, dry_run=dry_run, force=force)


def uninstall_harness(workspace: Path, harness: str, *, dry_run: bool = False) -> InstallResult:
    workspace = workspace.resolve()
    if harness not in HARNESSES:
        raise InstallConflictError(f"unknown harness {harness!r}")
    if harness == "opencode":
        return _uninstall_opencode(workspace, dry_run=dry_run)
    return _uninstall_json(workspace, harness, dry_run=dry_run)


def probe_harness(harness: str) -> dict[str, Any]:
    """Version probe only: no model call, bounded subprocess, no shell."""
    binary = None
    version = None
    for candidate in _BINARIES.get(harness, ()):
        found = shutil.which(candidate)
        if found:
            binary = found
            try:
                proc = subprocess.run(
                    [found, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                out = (proc.stdout or proc.stderr or "").strip().splitlines()
                version = out[0].strip() if out else None
            except (OSError, subprocess.TimeoutExpired):
                version = None
            break
    return {
        "harness": harness,
        "binary": binary,
        "version": version,
        "state": "available" if binary else "unavailable",
        "capabilities": CAPABILITIES.get(harness, []),
    }
