"""Capability-aware measurement contracts (ARCH §11.1).

Four measurement classes stay distinct and are never substituted for one
another: exact serialized bytes, estimated tokens, harness-reported usage and
provider-reported usage. Missing values stay ``None`` (unavailable), never
zero. An interceptor that only observes API responses cannot establish
hidden provider-side consumption, so provider-reported usage is not verified
complete task-level accounting.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class MeasurementClass(StrEnum):
    EXACT_BYTES = "exact_serialized_bytes"
    ESTIMATED_TOKENS = "estimated_tokens"
    HARNESS_REPORTED = "harness_reported_tokens"
    PROVIDER_REPORTED = "provider_reported_usage"
    UNAVAILABLE = "unavailable"


def exact_bytes(data: bytes | str) -> int:
    """Exact serialized byte count of the payload as observed at this boundary."""
    return len(data if isinstance(data, bytes) else data.encode("utf-8"))


def estimate_tokens(byte_count: int) -> int:
    """Documented bytes/4 estimate; never presented as an actual token count."""
    if byte_count < 0:
        raise ValueError("byte_count must be >= 0")
    return (byte_count + 3) // 4


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _mapping_or_none(value: object) -> Mapping[str, object] | None:
    return value if isinstance(value, Mapping) else None


@dataclass(frozen=True)
class ProviderUsage:
    """Provider-reported usage exactly as observed, normalized per semantics.

    Components absent from the provider payload stay ``None``. ``raw`` keeps
    the provider payload so version-specific fields remain auditable; it holds
    response-body numbers only, never headers or credentials.

    OpenAI-compatible Chat Completions reports prompt/completion tokens as
    inclusive totals with cached input and reasoning as subsets, so the single
    counted total is ``input + output`` and subsets are never added again.
    """

    provider: str
    request_id: str
    attempt_id: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_write_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    cached_subset_of_input: bool = True
    reasoning_subset_of_output: bool = True
    raw: Mapping[str, object] = field(default_factory=dict)

    def single_count_total(self) -> int | None:
        """One counted total, or None when the provider did not report enough.

        Subset components (cache reads, reasoning) are breakdowns and are not
        added again. A partial payload never becomes a smaller total.
        """
        if self.input_tokens is not None and self.output_tokens is not None:
            total = self.input_tokens + self.output_tokens
            if not self.cached_subset_of_input and self.cached_input_tokens is not None:
                total += self.cached_input_tokens
            if not self.reasoning_subset_of_output and self.reasoning_tokens is not None:
                total += self.reasoning_tokens
            return total
        if (
            self.input_tokens is None
            and self.output_tokens is None
            and self.total_tokens is not None
        ):
            return self.total_tokens
        return None

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "request_id": self.request_id,
            "attempt_id": self.attempt_id,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "cache_write_input_tokens": self.cache_write_input_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "cached_subset_of_input": self.cached_subset_of_input,
            "reasoning_subset_of_output": self.reasoning_subset_of_output,
            "single_count_total": self.single_count_total(),
            "provenance": MeasurementClass.PROVIDER_REPORTED.value,
            "raw": dict(self.raw),
        }


def openai_provider_usage(
    usage: Mapping[str, object] | None,
    *,
    provider: str,
    request_id: str,
    attempt_id: str,
) -> ProviderUsage | None:
    """Normalize an OpenAI-compatible ``usage`` object; absent stays absent.

    Returns ``None`` when the provider reported no usage at all, so the caller
    records ``unavailable`` instead of a zero-token event.
    """
    if usage is None:
        return None
    input_tokens = _int_or_none(usage.get("prompt_tokens"))
    output_tokens = _int_or_none(usage.get("completion_tokens"))
    total_tokens = _int_or_none(usage.get("total_tokens"))
    prompt_details = _mapping_or_none(usage.get("prompt_tokens_details"))
    completion_details = _mapping_or_none(usage.get("completion_tokens_details"))
    cached = _int_or_none(prompt_details.get("cached_tokens")) if prompt_details else None
    if cached is None:
        cached = _int_or_none(usage.get("cached_tokens"))
    cache_write = _int_or_none(prompt_details.get("cache_write_tokens")) if prompt_details else None
    reasoning = (
        _int_or_none(completion_details.get("reasoning_tokens")) if completion_details else None
    )
    if reasoning is None:
        reasoning = _int_or_none(usage.get("reasoning_tokens"))
    if (
        input_tokens is None
        and output_tokens is None
        and total_tokens is None
        and cached is None
        and cache_write is None
        and reasoning is None
    ):
        return None
    return ProviderUsage(
        provider=provider,
        request_id=request_id,
        attempt_id=attempt_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cached_input_tokens=cached,
        cache_write_input_tokens=cache_write,
        reasoning_tokens=reasoning,
        raw=dict(usage),
    )


def usage_from_body(body: bytes) -> Mapping[str, object] | None:
    """Provider usage from a JSON response body, if the body reports one."""
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(parsed, Mapping):
        return None
    usage = parsed.get("usage")
    return usage if isinstance(usage, Mapping) else None


@dataclass(frozen=True)
class InterceptionMeasurement:
    """What one intercepted request/response exchange actually observed.

    Byte counts and token estimates describe this boundary only. Provider
    usage is whatever the upstream response reported; ``None`` means
    unavailable. No field claims verified complete task-level consumption.
    """

    request_id: str
    attempt_id: str
    stream: bool
    request_bytes: int
    request_token_estimate: int
    original_request_bytes: int | None = None
    original_request_token_estimate: int | None = None
    response_bytes: int | None = None
    response_token_estimate: int | None = None
    status_code: int | None = None
    provider_usage: ProviderUsage | None = None
    optimized_messages: int = 0
    bypassed_messages: int = 0
    duration_ms: int | None = None
    error: str | None = None
    accounting_scope: str = "interceptor_observed_request"

    def to_dict(self) -> dict[str, object]:
        return {
            "request_id": self.request_id,
            "attempt_id": self.attempt_id,
            "stream": self.stream,
            "request_bytes": self.request_bytes,
            "request_token_estimate": self.request_token_estimate,
            "original_request_bytes": self.original_request_bytes,
            "original_request_token_estimate": self.original_request_token_estimate,
            "request_bytes_reduction": (
                self.original_request_bytes - self.request_bytes
                if self.original_request_bytes is not None
                else None
            ),
            "request_token_estimate_reduction": (
                self.original_request_token_estimate - self.request_token_estimate
                if self.original_request_token_estimate is not None
                else None
            ),
            "response_bytes": self.response_bytes,
            "response_token_estimate": self.response_token_estimate,
            "status_code": self.status_code,
            "provider_usage": self.provider_usage.to_dict() if self.provider_usage else None,
            "optimized_messages": self.optimized_messages,
            "bypassed_messages": self.bypassed_messages,
            "duration_ms": self.duration_ms,
            "error": self.error,
            "accounting_scope": self.accounting_scope,
            "verified_task_level_consumption": False,
            "measurement_classes": {
                "request_bytes": MeasurementClass.EXACT_BYTES.value,
                "original_request_bytes": (
                    MeasurementClass.EXACT_BYTES.value
                    if self.original_request_bytes is not None
                    else MeasurementClass.UNAVAILABLE.value
                ),
                "response_bytes": (
                    MeasurementClass.EXACT_BYTES.value
                    if self.response_bytes is not None
                    else MeasurementClass.UNAVAILABLE.value
                ),
                "token_estimates": MeasurementClass.ESTIMATED_TOKENS.value,
                "provider_usage": (
                    MeasurementClass.PROVIDER_REPORTED.value
                    if self.provider_usage is not None
                    else MeasurementClass.UNAVAILABLE.value
                ),
                "harness_reported": MeasurementClass.UNAVAILABLE.value,
            },
        }
