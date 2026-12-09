"""Context engine core: fidelity, selection admission, rendering (ARCH §5).

Pure synchronous functions over typed values. Deterministic ranking and
rendering: same inputs always produce byte-identical output, with no clocks,
randomness, or timestamps in the rendered surface (cache-aware stability).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from asep.core.information import SourceSpan

ESTIMATE_KIND = "estimated:bytes/4"


class Fidelity(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"
    AUTO = "auto"


class Sufficiency(StrEnum):
    SUFFICIENT = "sufficient_for_declared_scope"
    PARTIAL = "partial"
    UNKNOWN = "unknown"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class ContextRequest:
    query: str = ""
    anchors: tuple[str, ...] = ()
    fidelity: Fidelity = Fidelity.AUTO
    budget_tokens: int | None = None
    high_risk: bool = False
    expand_hops: int = 2
    max_candidates: int = 64
    purpose: str = ""

    def __post_init__(self) -> None:
        if self.budget_tokens is not None and self.budget_tokens < 0:
            raise ValueError("budget_tokens must be >= 0")
        if self.expand_hops < 0:
            raise ValueError("expand_hops must be >= 0")
        if self.max_candidates < 1:
            raise ValueError("max_candidates must be >= 1")


@dataclass(frozen=True)
class Candidate:
    ref_id: str
    relpath: str
    qualified_name: str
    match_kind: str  # anchor | symbol | dependency | lexical
    lexical_count: int = 0
    symbol_id: str | None = None
    # Established required evidence (e.g. a direct dependency of an anchor):
    # admission may not silently drop it.
    mandatory: bool = False


_MATCH_WEIGHTS = {"anchor": 100, "symbol": 80, "dependency": 40, "lexical": 10}


def rank_candidates(candidates: list[Candidate] | tuple[Candidate, ...]) -> list[Candidate]:
    """Best first; exact anchors beat names beat lexical. Stable tie-breaks."""

    def key(c: Candidate) -> tuple[object, ...]:
        score = _MATCH_WEIGHTS.get(c.match_kind, 0) + min(c.lexical_count, 50)
        return (-score, c.relpath, c.qualified_name, c.ref_id, c.symbol_id or "")

    return sorted(candidates, key=key)


def resolve_fidelity(requested: Fidelity, *, high_risk: bool) -> Fidelity:
    """AUTO resolves to L3; high-risk work is never served below L3."""
    if requested is Fidelity.AUTO:
        return Fidelity.L3
    if high_risk and requested in (Fidelity.L0, Fidelity.L1, Fidelity.L2):
        return Fidelity.L3
    return requested


def estimate_tokens(text: str) -> int:
    """Calibrated-by-default estimate; provenance is always 'estimated'."""
    size = len(text.encode("utf-8"))
    return (size + 3) // 4


@dataclass(frozen=True)
class BudgetedItem:
    item_id: str
    cost: int
    mandatory: bool = False


@dataclass(frozen=True)
class OmittedItem:
    item_id: str
    reason: str


def admit_items(
    items: list[BudgetedItem] | tuple[BudgetedItem, ...],
    *,
    budget_tokens: int | None,
    overhead: int = 0,
) -> tuple[list[BudgetedItem], list[OmittedItem]]:
    """Atomic admission: an item is admitted whole or omitted with a reason.

    Mandatory items are considered first; admission never truncates an item.
    `overhead` reserves the fixed cost of mandatory metadata (headers,
    omitted/unknown lines) that is always emitted with the bundle (B03):
    items are admitted only within `budget_tokens - overhead`.
    """
    if budget_tokens is None:
        return list(items), []
    if overhead < 0:
        raise ValueError("overhead must be >= 0")
    remaining = budget_tokens - overhead
    admitted_ids: set[str] = set()
    ordered = [i for i in items if i.mandatory] + [i for i in items if not i.mandatory]
    for item in ordered:
        if item.cost <= remaining:
            admitted_ids.add(item.item_id)
            remaining -= item.cost
    admitted = [i for i in items if i.item_id in admitted_ids]
    omitted = [
        OmittedItem(item_id=i.item_id, reason="budget")
        for i in items
        if i.item_id not in admitted_ids
    ]
    return admitted, omitted


def sufficiency_for(
    *,
    anchors_resolved: bool,
    mandatory_omitted: bool,
    any_items: bool,
    complete: bool = True,
) -> Sufficiency:
    """SUFFICIENT requires every required evidence class established (B02).

    `complete=False` marks known-incomplete coverage (ambiguous anchors,
    unresolved mandatory dependencies, incomplete discovery, truncated
    expansion, unavailable sources, or query-only retrieval without
    established semantic coverage): never sufficient.
    """
    if not any_items:
        return Sufficiency.BLOCKED if anchors_resolved else Sufficiency.UNKNOWN
    if mandatory_omitted or not anchors_resolved or not complete:
        return Sufficiency.PARTIAL
    return Sufficiency.SUFFICIENT


def merge_spans(spans: list[SourceSpan] | tuple[SourceSpan, ...]) -> list[SourceSpan]:
    """Merge overlapping/adjacent spans per (ref, version); deterministic."""
    groups: dict[tuple[str, str], list[SourceSpan]] = {}
    for span in spans:
        groups.setdefault((span.ref_id, span.version_digest), []).append(span)
    merged: list[SourceSpan] = []
    for (ref_id, version), group in sorted(groups.items()):
        ordered = sorted(group, key=lambda s: (s.start, s.end))
        start, end = ordered[0].start, ordered[0].end
        line_start, line_end = ordered[0].line_start, ordered[0].line_end
        for span in ordered[1:]:
            if span.start <= end:  # overlap or adjacency (end is exclusive)
                end = max(end, span.end)
                line_start = min(line_start, span.line_start)
                line_end = max(line_end, span.line_end)
            else:
                merged.append(SourceSpan(ref_id, version, start, end, line_start, line_end))
                start, end = span.start, span.end
                line_start, line_end = span.line_start, span.line_end
        merged.append(SourceSpan(ref_id, version, start, end, line_start, line_end))
    return merged


@dataclass(frozen=True)
class BundleItem:
    ref_id: str
    relpath: str
    version_digest: str
    fidelity: Fidelity
    body: str
    span: SourceSpan | None = None
    encoding: str = "utf-8"
    provenance: str = "workspace"

    def header_line(self) -> str:
        """Exact per-item header line emitted by `render_text` (A03)."""
        span_desc = (
            f"lines={self.span.line_start}-{self.span.line_end} "
            f"bytes={self.span.start}-{self.span.end}"
            if self.span
            else "span=whole"
        )
        return (
            f"--- {self.relpath} ref={self.ref_id} version={self.version_digest[:12]} "
            f"fidelity={self.fidelity.value} {span_desc} "
            f"encoding={self.encoding} provenance={self.provenance} ---"
        )

    @property
    def cost_estimate(self) -> int:
        # Complete emitted block: header line + body + separators (A03).
        return estimate_tokens(self.header_line() + "\n" + self.body) + 2


@dataclass(frozen=True)
class OmittedRef:
    ref_id: str
    relpath: str
    reason: str


@dataclass(frozen=True)
class ContextBundle:
    workspace_id: str
    generation: int
    sufficiency: Sufficiency
    items: tuple[BundleItem, ...] = ()
    omitted: tuple[OmittedRef, ...] = ()
    unknown: tuple[str, ...] = ()
    budget_tokens: int | None = None
    used_estimate_tokens: int = 0
    estimate_kind: str = ESTIMATE_KIND
    extra: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "workspace_id": self.workspace_id,
            "generation": self.generation,
            "sufficiency": self.sufficiency.value,
            "budget_tokens": self.budget_tokens,
            "used_estimate_tokens": self.used_estimate_tokens,
            "estimate_kind": self.estimate_kind,
            "items": [
                {
                    "ref": item.ref_id,
                    "relpath": item.relpath,
                    "version": item.version_digest,
                    "fidelity": item.fidelity.value,
                    "encoding": item.encoding,
                    "provenance": item.provenance,
                    "span": (
                        {
                            "start": item.span.start,
                            "end": item.span.end,
                            "line_start": item.span.line_start,
                            "line_end": item.span.line_end,
                        }
                        if item.span
                        else None
                    ),
                    "body": item.body,
                }
                for item in self.items
            ],
            "omitted": [
                {"ref": o.ref_id, "relpath": o.relpath, "reason": o.reason} for o in self.omitted
            ],
            "unknown": list(self.unknown),
        }


def render_text(bundle: ContextBundle) -> str:
    """Deterministic text rendering; stable prefix, sorted items."""
    header = (
        f"asep-context v1 workspace={bundle.workspace_id} generation={bundle.generation} "
        f"sufficiency={bundle.sufficiency.value} budget={bundle.budget_tokens} "
        f"used_estimate={bundle.used_estimate_tokens} estimate={bundle.estimate_kind}"
    )
    lines = [header]
    ordered = sorted(
        bundle.items,
        key=lambda i: (i.relpath, i.span.start if i.span else 0, i.ref_id),
    )
    for item in ordered:
        lines.append(item.header_line())
        lines.append(item.body.rstrip("\n"))
    for omitted in bundle.omitted:
        lines.append(
            f"omitted: ref={omitted.ref_id} relpath={omitted.relpath} reason={omitted.reason}"
        )
    for unknown in bundle.unknown:
        lines.append(f"unknown: {unknown}")
    return "\n".join(lines) + "\n"
