"""Deterministic optimization core (ARCH §5, §7).

Evidence-preserving tool-output filters for known formats, conservative
admission/bypass, and bounded dependency traversal. Unknown, malformed,
sensitive, small, or unrecoverable input always passes through unchanged.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MARKER = "asep-filtered:"
BYPASS_MAX_BYTES = 1024

# The application layer appends this line to every transformed result; its
# estimated cost is reserved in the net-benefit check so a transformation
# never increases estimated tokens once the wrapper is included (A12).
RECOVERY_WRAPPER_TEMPLATE = (
    "\nOriginal authorized output: ref=blob:{digest}; retained version={digest}\n"
)


def recovery_wrapper_line(digest: str) -> str:
    return RECOVERY_WRAPPER_TEMPLATE.format(digest=digest)


def _estimate_tokens(text: str) -> int:
    return (len(text.encode("utf-8")) + 3) // 4


RECOVERY_WRAPPER_TOKENS = _estimate_tokens(RECOVERY_WRAPPER_TEMPLATE.format(digest="0" * 64))

_COMMAND_PATTERNS = {
    "pytest": re.compile(r"\bpytest\b|\bpy\.test\b"),
    "compiler": re.compile(
        r"\b(gcc|g\+\+|cc|c\+\+|clang|clang\+\+|rustc|cargo|javac|tsc|dotnet)\b"
        r"|\bgo build\b|\bmvn\b|\bgradle\b"
    ),
    "git": re.compile(r"\bgit\s+(status|diff|log)\b"),
}

_PYTEST_BANNER = re.compile(r"^={3,}.*(?:test session starts|\bin \d[\d.]*s\b).*={3,}$")
_FRAME_LINE = re.compile(r"^\s*File \"|^\S.*:\d+: in \S+")
_FAILURE_HEADER = re.compile(r"^_{2,} .* _{2,}$")

_SENSITIVE_PATTERNS = (
    re.compile(r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?i)\b(?:password|passwd|api[_-]?key|secret|access[_-]?token)\b\s*[:=]\s*\S{4,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{20,}"),
)

_PYTEST_SUMMARY = re.compile(
    r"(\d+) (failed|passed|errors?|warnings?|skipped|xfailed|xpassed|deselected)"
)
_COMPILER_LINE = re.compile(
    r":\d+:\d+: (?:fatal )?error:|:?\d+:\d+: (?:fatal )?error:|:\d+:\d+: warning:"
)
_GIT_PORCELAIN = re.compile(r"^[ MARCDU?!]{2} ")
_GIT_LONG_MARKERS = (
    "On branch",
    "Changes to be committed",
    "Changes not staged for commit",
    "Untracked files",
)


def looks_sensitive(text: str) -> bool:
    return any(pattern.search(text) for pattern in _SENSITIVE_PATTERNS)


def should_bypass(
    *, original_bytes: int, recoverable: bool, supported: bool, sensitive: bool
) -> bool:
    """Conservative admission (ARCH §5): bypass when recovery, format support,
    or positive net benefit is unknown, or the original is already small."""
    if sensitive or not recoverable or not supported:
        return True
    return original_bytes <= BYPASS_MAX_BYTES


@dataclass(frozen=True)
class ExecutionEvidence:
    tool: str
    output: str
    exit_code: int | None = None
    signal: int | None = None
    status: str | None = None  # success | failure | unknown (derived if None)
    attempt_id: str = ""
    truncated: bool = False
    command: str = ""

    def effective_status(self) -> str:
        if self.status:
            return self.status
        if self.exit_code is None:
            return "unknown"
        return "success" if self.exit_code == 0 else "failure"


@dataclass(frozen=True)
class FilterResult:
    action: str  # pass | transform
    output: str
    format: str = "unknown"
    omitted_lines: int = 0
    diagnostics: tuple[str, ...] = ()


def _header(evidence: ExecutionEvidence, fmt: str, omitted: int) -> str:
    return (
        f"{MARKER} tool={evidence.tool} format={fmt} exit={evidence.exit_code} "
        f"signal={evidence.signal} status={evidence.effective_status()} "
        f"truncated={evidence.truncated} omitted_lines={omitted}"
    )


def _pass(evidence: ExecutionEvidence, fmt: str, reason: str) -> FilterResult:
    return FilterResult(action="pass", output=evidence.output, format=fmt, diagnostics=(reason,))


def _pytest_filter(
    evidence: ExecutionEvidence, lines: list[str], *, strict: bool
) -> FilterResult | None:
    # No command identity: require banner structure, or real FAILED summary
    # lines (path::test shape) that prose does not produce.
    has_banner = any(_PYTEST_BANNER.match(line.strip()) for line in lines)
    has_failed = any(
        (line.startswith("FAILED ") or line.startswith("ERROR ")) and "::" in line for line in lines
    )
    if strict and not (has_banner or has_failed):
        return None
    summary: re.Match[str] | None = None
    summary_line = ""
    for line in lines:
        found = _PYTEST_SUMMARY.findall(line)
        if found and ("passed" in line or "failed" in line or "error" in line):
            match = _PYTEST_SUMMARY.search(line)
            if match:
                summary, summary_line = match, line
    failed_lines = [line for line in lines if line.startswith("FAILED ")]
    if summary is None and not failed_lines:
        return None

    counts: dict[str, int] = {}
    for amount, label in _PYTEST_SUMMARY.findall(summary_line):
        counts[label.rstrip("s")] = int(amount)
    kept: list[str] = []
    in_warnings = False
    for line in lines:
        stripped = line.strip()
        if "warnings summary" in line:
            in_warnings = True
            continue
        if in_warnings:
            if line.startswith("===") or line.startswith("---"):
                in_warnings = False
            elif stripped:
                kept.append(stripped)
                continue
        if line.startswith("FAILED ") or line.startswith("ERROR "):
            kept.append(line.strip())
        elif (
            stripped.startswith("E ")
            or "AssertionError" in line
            or ("assert " in stripped and ("==" in stripped or "!=" in stripped))
            or _FRAME_LINE.match(line)
            or stripped.startswith(">")
            or _FAILURE_HEADER.match(stripped)
        ):
            kept.append(stripped)
    total_lines = len(lines)
    omitted = max(0, total_lines - len(kept))
    if summary is None:
        # Never fabricate counts the output did not report.
        count_text = f"{len(failed_lines)} failed (from FAILED lines; summary absent)"
    else:
        parts = counts.get("failed", 0), counts.get("passed", 0)
        count_text = f"{parts[0]} failed, {parts[1]} passed"
        extra = {k: v for k, v in counts.items() if k not in ("failed", "passed") and v}
        if extra:
            count_text += ", " + ", ".join(f"{v} {k}" for k, v in sorted(extra.items()))
    body = [_header(evidence, "pytest", omitted), f"pytest: {count_text}"]
    body.extend(kept)
    return FilterResult(
        action="transform", output="\n".join(body) + "\n", format="pytest", omitted_lines=omitted
    )


def _compiler_filter(
    evidence: ExecutionEvidence, lines: list[str], *, strict: bool
) -> FilterResult | None:
    diagnostics: list[str] = []
    seen: dict[str, int] = {}
    for line in lines:
        is_note = line.strip().startswith("note:")
        if _COMPILER_LINE.search(line) or is_note:
            seen[line] = seen.get(line, 0) + 1
            if seen[line] == 1:
                diagnostics.append(line)
    # Compile-note lines are diagnostic context: keep them (deduped above).
    diagnostics = [
        ln for ln in diagnostics if _COMPILER_LINE.search(ln) or ln.strip().startswith("note:")
    ]
    if not any(_COMPILER_LINE.search(ln) for ln in diagnostics):
        return None
    if strict:
        nonblank = [ln for ln in lines if ln.strip()]
        diag_count = sum(1 for ln in diagnostics if _COMPILER_LINE.search(ln))
        # Diagnostic-bearing lines include compiler notes; count them in the
        # raw output (dedup would collapse repeated notes). Scattered
        # lookalikes in prose stay a small minority.
        bearing = sum(
            1 for ln in lines if _COMPILER_LINE.search(ln) or ln.strip().startswith("note:")
        )
        if diag_count < 1 or bearing < 3 or (nonblank and bearing < 0.25 * len(nonblank)):
            return None
    omitted = max(0, len(lines) - len(diagnostics))
    body = [_header(evidence, "compiler", omitted)]
    body.extend(diagnostics)
    repeated = {ln: n for ln, n in seen.items() if n > 1}
    for line, count in repeated.items():
        body.append(f"(repeated x{count}: {line})")
    return FilterResult(
        action="transform", output="\n".join(body) + "\n", format="compiler", omitted_lines=omitted
    )


def _git_filter(
    evidence: ExecutionEvidence, lines: list[str], *, strict: bool
) -> FilterResult | None:
    porcelain = [line for line in lines if _GIT_PORCELAIN.match(line)]
    nonblank = [line for line in lines if line.strip()]
    if len(porcelain) >= 10 and len(porcelain) == len(nonblank):
        # Group by XY status: every filename survives, prefix repetition does not.
        groups: dict[str, list[str]] = {}
        order: list[str] = []
        for line in porcelain:
            code, path = line[:2], line[3:]
            if code not in groups:
                groups[code] = []
                order.append(code)
            groups[code].append(path)
        omitted = max(0, len(lines) - len(porcelain))
        body = [_header(evidence, "git", omitted), f"git: {len(porcelain)} entries"]
        for code in order:
            files = groups[code]
            body.append(f"{code} x{len(files)}:")
            body.extend(f"  {path}" for path in files)
        return FilterResult(
            action="transform", output="\n".join(body) + "\n", format="git", omitted_lines=omitted
        )
    if lines and any(
        marker in lines[0] or marker in "\n".join(lines[:3]) for marker in _GIT_LONG_MARKERS
    ):
        kept = [line for line in lines if line.strip() and not line.strip().startswith("(use ")]
        if len(lines) > 20 and len(kept) < len(lines):
            omitted = len(lines) - len(kept)
            body = [_header(evidence, "git", omitted)]
            body.extend(kept)
            return FilterResult(
                action="transform",
                output="\n".join(body) + "\n",
                format="git",
                omitted_lines=omitted,
            )
    return None


def transform_tool_output(evidence: ExecutionEvidence, *, recoverable: bool) -> FilterResult:
    """Transform known evidence-preserving formats; otherwise pass through.

    Never reruns commands, never hides material failures/warnings, never
    transforms sensitive or unrecoverable output, and is idempotent.
    """
    output = evidence.output
    if output.startswith(MARKER):
        return _pass(evidence, "already-filtered", "already transformed")
    if looks_sensitive(output):
        return _pass(evidence, "unknown", "sensitive content")
    if evidence.effective_status() == "unknown":
        return _pass(evidence, "unknown", "missing structured status")
    size = len(output.encode("utf-8"))
    if not recoverable:
        return _pass(evidence, "unknown", "original not recoverable")
    if size <= BYPASS_MAX_BYTES:
        return _pass(evidence, "unknown", "small output bypass")

    lines = output.splitlines()
    command = evidence.command.strip().lower()
    original_est = _estimate_tokens(output)
    for fmt, fn in (
        ("pytest", _pytest_filter),
        ("compiler", _compiler_filter),
        ("git", _git_filter),
    ):
        if command:
            if not _COMMAND_PATTERNS[fmt].search(command):
                continue  # command identity contradicts this format
            strict = False
        else:
            strict = True  # no command identity: validated structure required
        result = fn(evidence, lines, strict=strict)
        if result is None:
            continue
        # Net-benefit gate includes the recovery wrapper the caller appends;
        # character counts are not tokens (A12).
        if _estimate_tokens(result.output) + RECOVERY_WRAPPER_TOKENS < original_est:
            return result
    return _pass(evidence, "unknown", "unknown format")


@dataclass(frozen=True)
class ExpansionResult:
    visited: tuple[str, ...]
    unresolved: tuple[str, ...]
    truncated: bool = False


def expand_dependencies(
    graph: Mapping[str, Sequence[str]],
    *,
    seeds: Sequence[str],
    max_hops: int = 2,
    max_candidates: int = 64,
) -> ExpansionResult:
    """Bounded BFS with a visited set; cycles terminate, order deterministic."""
    visited: list[str] = []
    seen: set[str] = set()
    unresolved: set[str] = set()
    truncated = False
    frontier: list[str] = []
    for seed in seeds:
        if seed in graph:
            if seed not in seen and len(visited) < max_candidates:
                seen.add(seed)
                visited.append(seed)
                frontier.append(seed)
            elif seed not in seen:
                truncated = True
        else:
            unresolved.add(seed)
    hops = 0
    while frontier and hops < max_hops:
        next_frontier: list[str] = []
        for node in frontier:
            for neighbor in sorted(graph[node]):
                if neighbor not in graph:
                    unresolved.add(neighbor)
                elif neighbor not in seen:
                    if len(visited) < max_candidates:
                        seen.add(neighbor)
                        visited.append(neighbor)
                        next_frontier.append(neighbor)
                    else:
                        truncated = True
        frontier = next_frontier
        hops += 1
    if frontier and hops >= max_hops:
        # Hop limit stopped traversal with unvisited neighbors remaining:
        # coverage beyond the horizon is unknown, not established (B02).
        for node in frontier:
            for neighbor in graph.get(node, ()):
                if neighbor in graph and neighbor not in seen:
                    truncated = True
    return ExpansionResult(
        visited=tuple(visited), unresolved=tuple(sorted(unresolved)), truncated=truncated
    )
