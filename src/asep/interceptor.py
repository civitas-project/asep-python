"""Optional local request interceptor for OpenAI-compatible Chat Completions.

This is a bounded, explicitly configured API boundary between a compatible
harness and one authorized upstream endpoint. It is not a model router, a
credential manager, a replacement harness, a provider fallback system, a
mandatory daemon or a general-purpose network proxy:

- it binds locally by default and serves only the chat-completions paths;
- it forwards only to the single configured upstream URL, following no
  redirects and ignoring proxy environment variables;
- it preserves request/response status, streaming and error semantics and
  never retries implicitly;
- it never logs or persists credentials, prompts or tool text;
- optimization is off by default and, when enabled, reuses the existing
  deterministic tool-output filter with authorized exact recovery.

Observation-only mode still records capability-aware measurements: exact
serialized payload bytes, documented token estimates, and provider-reported
usage when the upstream actually reports it. Missing usage stays unavailable.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import copy
import ipaddress
import json
import logging
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
import uvicorn
from starlette.applications import Starlette
from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from asep.application import AsepService
from asep.core.interception import (
    already_transformed,
    classify_chat_request,
    observable_execution_status,
    tool_origin_index,
    verify_optimized_request,
)
from asep.core.measurement import (
    InterceptionMeasurement,
    ProviderUsage,
    estimate_tokens,
    exact_bytes,
    openai_provider_usage,
    usage_from_body,
)

LOG = logging.getLogger("asep.interceptor")

CHAT_COMPLETION_PATHS = frozenset({"/v1/chat/completions", "/chat/completions"})
RECOVERY_SURFACES = frozenset({"mcp", "cli"})
DEFAULT_MAX_REQUEST_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_RESPONSE_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_SSE_LINE_BYTES = 1024 * 1024
_HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)
# Never forwarded from the client, never derived from the client request.
_REQUEST_DROP = _HOP_BY_HOP | {"host", "content-length", "accept-encoding"}
# Describe the wire framing httpx already decoded; forwarding them would lie.
_RESPONSE_DROP = _HOP_BY_HOP | {"content-length", "content-encoding"}


class ClientDisconnected(Exception):
    """The requesting client went away before an upstream reply arrived."""


class ResponseTooLarge(Exception):
    """The upstream response exceeded the configured observation bound."""


class IncompleteStream(Exception):
    """The upstream stream ended without protocol-appropriate completion evidence."""


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class InterceptorConfig:
    upstream_url: str
    host: str = "127.0.0.1"
    port: int = 8765
    workspace: Path | None = None
    optimize: bool = False
    recovery_surface: str | None = None
    record_path: Path | None = None
    timeout_seconds: float = 60.0
    stream_idle_timeout_seconds: float = 300.0
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        parts = urlsplit(self.upstream_url)
        if parts.scheme not in ("http", "https"):
            raise ValueError("upstream URL must use http or https")
        if not parts.hostname:
            raise ValueError("upstream URL must name a host")
        if parts.username or parts.password:
            raise ValueError("upstream URL must not embed credentials")
        if parts.query or parts.fragment:
            raise ValueError("upstream URL must not carry a query or fragment")
        if not (0 <= self.port <= 65535):
            raise ValueError("port must be within 0..65535")
        if not _is_loopback(self.host):
            raise ValueError("only loopback binds are supported (127.0.0.0/8, ::1, localhost)")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout must be positive")
        if self.stream_idle_timeout_seconds <= 0:
            raise ValueError("stream idle timeout must be positive")
        if self.max_request_bytes <= 0:
            raise ValueError("max_request_bytes must be positive")
        if self.max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        if self.recovery_surface is not None and self.recovery_surface not in RECOVERY_SURFACES:
            raise ValueError(f"unsupported recovery surface: {self.recovery_surface}")
        if self.optimize:
            if self.workspace is None:
                raise ValueError("optimization requires an authorized workspace")
            if not self.workspace.is_dir():
                raise ValueError(f"workspace is not a directory: {self.workspace}")
            if self.recovery_surface is None:
                raise ValueError(
                    "optimization requires an authorized recovery surface (mcp or cli)"
                )


def _error_body(message: str, *, error_type: str, code: str) -> dict[str, object]:
    return {"error": {"message": message, "type": error_type, "code": code}}


def _error_response(status_code: int, message: str, *, error_type: str, code: str) -> Response:
    return Response(
        json.dumps(_error_body(message, error_type=error_type, code=code)),
        status_code=status_code,
        media_type="application/json",
    )


def _upstream_request_headers(request: Request) -> list[tuple[str, str]]:
    headers: list[tuple[str, str]] = []
    for key, value in request.headers.items():
        if key.lower() in _REQUEST_DROP:
            continue
        headers.append((key, value))
    return headers


def _downstream_raw_headers(
    headers: httpx2.Headers, *, content_length: int | None
) -> list[tuple[bytes, bytes]]:
    """End-to-end headers with multiplicity preserved (no framing headers)."""
    raw: list[tuple[bytes, bytes]] = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in headers.multi_items()
        if key.lower() not in _RESPONSE_DROP
    ]
    if content_length is not None:
        raw.append((b"content-length", str(content_length).encode("ascii")))
    return raw


class SseUsageObserver:
    """Passive SSE reader: forwards every byte, remembers only provider usage.

    It never rewrites chunks and keeps bounded state. If a line exceeds the
    bound, observation stops and usage stays unavailable for that response.
    """

    def __init__(self, max_line_bytes: int = DEFAULT_MAX_SSE_LINE_BYTES) -> None:
        self._buffer = b""
        self._max_line_bytes = max_line_bytes
        self._usage: Mapping[str, object] | None = None
        self._terminal = False
        self._stopped = False

    def feed(self, chunk: bytes) -> None:
        if self._stopped:
            return
        self._buffer += chunk
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self._observe(line)
        if len(self._buffer) > self._max_line_bytes:
            self._stopped = True
            self._buffer = b""

    def finish(self) -> None:
        if self._buffer:
            self._observe(self._buffer)
            self._buffer = b""

    def _observe(self, line: bytes) -> None:
        stripped = line.strip()
        if not stripped.startswith(b"data:"):
            return
        data = stripped[5:].strip()
        if not data:
            return
        if data == b"[DONE]":
            self._terminal = True
            return
        try:
            parsed = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        if isinstance(parsed, Mapping):
            usage = parsed.get("usage")
            if isinstance(usage, Mapping):
                self._usage = usage
            choices = parsed.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if isinstance(choice, Mapping) and choice.get("finish_reason"):
                        self._terminal = True

    @property
    def usage(self) -> Mapping[str, object] | None:
        return self._usage

    @property
    def complete(self) -> bool:
        """A terminal SSE signal was observed; absence is never completion."""
        return self._terminal


class _RelayStreamingResponse(StreamingResponse):
    """StreamingResponse that also cleans up if the stream is never iterated."""

    def __init__(
        self,
        content: AsyncIterator[bytes],
        *,
        status_code: int,
        headers: Mapping[str, str],
        cleanup: Callable[[str], Awaitable[None]],
    ) -> None:
        super().__init__(content, status_code=status_code, headers=headers)
        self._cleanup = cleanup

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except asyncio.CancelledError:
            await self._cleanup("client_cancelled")
            raise
        except (OSError, ClientDisconnect):
            await self._cleanup("client_disconnected")
            raise
        except BaseException:
            await self._cleanup("stream_aborted")
            raise
        else:
            await self._cleanup("complete")


@dataclass
class _Timing:
    """One interception lifecycle, measured with a monotonic clock."""

    started: float
    classification_ms: int | None = None
    optimization_ms: int | None = None
    upstream_latency_ms: int | None = None
    streaming_ms: int | None = None

    def total_ms(self) -> int:
        return _elapsed_ms(self.started)


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


@dataclass(frozen=True)
class RecoveryBoundary:
    surface: str
    workspace_id: str
    verified: bool
    detail: str


def _recovery_payload_matches(payload: Mapping[str, object] | None, original: bytes) -> bool:
    if payload is None or payload.get("status") != "ok":
        return False
    encoded = payload.get("content_b64")
    if not isinstance(encoded, str):
        return False
    try:
        recovered = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        return False
    return recovered == original


async def _cli_json(workspace: Path, *arguments: str) -> dict[str, object] | None:
    """Invoke the actual CLI interface as a separate process."""

    def invoke() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "asep",
                *arguments,
                "--workspace",
                str(workspace),
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    completed = await asyncio.to_thread(invoke)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _mcp_payload(result: object) -> dict[str, object] | None:
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, Mapping):
        return dict(structured)
    content = getattr(result, "content", None)
    if isinstance(content, list) and content:
        text = getattr(content[0], "text", None)
        if isinstance(text, str):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


async def _mcp_recover(workspace: Path, ref: str) -> dict[str, object] | None:
    """Invoke the actual MCP stdio interface as a separate process."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "asep", "mcp", "--workspace", str(workspace)],
        cwd=str(workspace),
    )
    with open(os.devnull, "w", encoding="utf-8") as errlog:
        async with (
            stdio_client(parameters, errlog=errlog) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            result = await session.call_tool("recover", {"ref": ref})
    return _mcp_payload(result)


async def verify_recovery_boundary(service: AsepService, *, surface: str) -> RecoveryBoundary:
    """Prove exact recovery through the declared surface's real interface.

    A synthetic probe (no user data) is retained in this workspace and then
    recovered through the actual CLI subprocess or MCP stdio server that the
    receiving harness would use, and compared byte-exactly. For the CLI the
    workspace identity reported by that interface is checked as well. The
    harness's own access to the surface remains an explicit operator
    declaration, not something the interceptor can observe.
    """
    probe = f"asep-recovery-probe:{uuid.uuid4().hex}".encode()
    try:
        digest = await asyncio.to_thread(
            service.store.put_blob,
            probe,
            ref_id="interceptor-probe",
            relpath="<interceptor-probe>",
            expires_at=time.time() + 60.0,
        )
    except Exception as exc:  # noqa: BLE001 - unknown capability preserves original
        return RecoveryBoundary(
            surface=surface,
            workspace_id=service.scope.workspace_id,
            verified=False,
            detail=f"probe_retention_failed:{type(exc).__name__}",
        )
    ref = f"blob:{digest}"
    verified = False
    detail = "unsupported_surface"
    try:
        if surface == "cli":
            payload = await _cli_json(service.root, "recover", "--ref", ref)
            status = await _cli_json(service.root, "status")
            identity_ok = (
                status is not None and status.get("workspace_id") == service.scope.workspace_id
            )
            verified = identity_ok and _recovery_payload_matches(payload, probe)
            if verified:
                detail = "ok"
            elif not identity_ok:
                detail = "workspace_identity_mismatch"
            else:
                detail = str(payload.get("status") if payload else "invalid_cli_output")
        elif surface == "mcp":
            payload = await _mcp_recover(service.root, ref)
            verified = _recovery_payload_matches(payload, probe)
            detail = (
                "ok"
                if verified
                else str(payload.get("status") if payload else "invalid_mcp_output")
            )
    except Exception as exc:  # noqa: BLE001 - unknown capability preserves original
        verified, detail = False, f"probe_failed:{type(exc).__name__}"
    return RecoveryBoundary(
        surface=surface,
        workspace_id=service.scope.workspace_id,
        verified=verified,
        detail=detail,
    )


class RequestInterceptor:
    """ASGI app plus upstream forwarding for one configured endpoint."""

    def __init__(
        self,
        config: InterceptorConfig,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        service: AsepService | None = None,
    ) -> None:
        self.config = config
        self._transport = transport
        self._service = service
        self._optimize_lock = asyncio.Lock()
        self._recovery_boundary: RecoveryBoundary | None = None

    # -- app -----------------------------------------------------------------
    def app(self) -> Starlette:
        routes = [
            Route(path, self.chat_completions, methods=["POST"])
            for path in sorted(CHAT_COMPLETION_PATHS)
        ]
        return Starlette(routes=routes)

    def _client(self, *, streaming: bool) -> httpx2.AsyncClient:
        timeout = (
            httpx2.Timeout(
                connect=self.config.timeout_seconds,
                read=self.config.stream_idle_timeout_seconds,
                write=self.config.timeout_seconds,
                pool=self.config.timeout_seconds,
            )
            if streaming
            else httpx2.Timeout(self.config.timeout_seconds)
        )
        return httpx2.AsyncClient(
            transport=self._transport,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        )

    # -- request handling ----------------------------------------------------
    async def chat_completions(self, request: Request) -> Response:
        timing = _Timing(started=time.monotonic())
        body = await _read_bounded(request, self.config.max_request_bytes)
        if body is None:
            return _error_response(
                413,
                "request exceeds the configured interception bound",
                error_type="invalid_request_error",
                code="request_too_large",
            )
        request_id = _safe_request_id(request.headers.get("x-request-id"))
        parsed = _parse_json_object(body)
        stream = bool(parsed.get("stream")) if parsed is not None else False
        optimized = 0
        bypassed = 0
        forward_body = body
        if self.config.optimize and parsed is not None:
            forward_body, optimized, bypassed = await self._optimize(parsed, body, timing)
        original_request_bytes = exact_bytes(body)
        try:
            if stream:
                return await self._forward_streaming(
                    request,
                    forward_body,
                    request_id=request_id,
                    original_request_bytes=original_request_bytes,
                    timing=timing,
                    optimized=optimized,
                    bypassed=bypassed,
                )
            return await self._forward_once(
                request,
                forward_body,
                request_id=request_id,
                original_request_bytes=original_request_bytes,
                timing=timing,
                optimized=optimized,
                bypassed=bypassed,
            )
        except ClientDisconnected:
            self._record(
                self._measurement(
                    request_id=request_id,
                    stream=stream,
                    request_body=forward_body,
                    original_request_bytes=original_request_bytes,
                    timing=timing,
                    optimized=optimized,
                    bypassed=bypassed,
                    error="client_disconnected",
                    stream_outcome="client_disconnected" if stream else None,
                )
            )
            return Response(status_code=499)

    async def _forward_once(
        self,
        request: Request,
        body: bytes,
        *,
        request_id: str,
        original_request_bytes: int,
        timing: _Timing,
        optimized: int,
        bypassed: int,
    ) -> Response:
        headers = _upstream_request_headers(request)

        def measure(**fields: Any) -> InterceptionMeasurement:
            return self._measurement(
                request_id=request_id,
                request_body=body,
                original_request_bytes=original_request_bytes,
                timing=timing,
                optimized=optimized,
                bypassed=bypassed,
                **fields,
            )

        async with self._client(streaming=False) as client:
            upstream_request = client.build_request(
                "POST", self.config.upstream_url, content=body, headers=headers
            )
            upstream: httpx2.Response | None = None
            upstream_started = time.monotonic()
            try:
                upstream = await self._send_with_disconnect(client, upstream_request, request)
                content = await _read_response_bounded(upstream, self.config.max_response_bytes)
            except ResponseTooLarge:
                self._record(measure(stream=False, error="response_too_large"))
                return _error_response(
                    502,
                    "authorized upstream response exceeds the observation bound",
                    error_type="upstream_error",
                    code="upstream_response_too_large",
                )
            except httpx2.HTTPError as exc:
                self._record(measure(stream=False, error=type(exc).__name__))
                return _error_response(
                    502,
                    "authorized upstream request failed",
                    error_type="upstream_error",
                    code=type(exc).__name__,
                )
            finally:
                timing.upstream_latency_ms = _elapsed_ms(upstream_started)
                if upstream is not None:
                    await _close_quietly(upstream)
            assert upstream is not None
            provider_usage = self._provider_usage(usage_from_body(content), request_id, upstream)
            self._record(
                measure(
                    stream=False,
                    response_body=content,
                    status_code=upstream.status_code,
                    provider_usage=provider_usage,
                )
            )
            response = Response(content=content, status_code=upstream.status_code)
            response.raw_headers = _downstream_raw_headers(
                upstream.headers, content_length=len(content)
            )
            return response

    async def _forward_streaming(
        self,
        request: Request,
        body: bytes,
        *,
        request_id: str,
        original_request_bytes: int,
        timing: _Timing,
        optimized: int,
        bypassed: int,
    ) -> Response:
        headers = _upstream_request_headers(request)

        def measure(**fields: Any) -> InterceptionMeasurement:
            return self._measurement(
                request_id=request_id,
                request_body=body,
                original_request_bytes=original_request_bytes,
                timing=timing,
                optimized=optimized,
                bypassed=bypassed,
                **fields,
            )

        client = self._client(streaming=True)
        upstream_request = client.build_request(
            "POST", self.config.upstream_url, content=body, headers=headers
        )
        upstream_started = time.monotonic()
        try:
            upstream = await self._send_with_disconnect(client, upstream_request, request)
        except ClientDisconnected:
            await _close_quietly(client)
            raise
        except httpx2.HTTPError as exc:
            await _close_quietly(client)
            self._record(
                measure(stream=True, error=type(exc).__name__, stream_outcome="upstream_error")
            )
            return _error_response(
                502,
                "authorized upstream request failed",
                error_type="upstream_error",
                code=type(exc).__name__,
            )
        timing.upstream_latency_ms = _elapsed_ms(upstream_started)
        if upstream.status_code >= 400:
            # Error envelopes are ordinary JSON even for streaming requests:
            # relay status, headers and body exactly instead of a fake stream.
            # The same observation bound applies to this buffered path.
            try:
                content = await _read_response_bounded(upstream, self.config.max_response_bytes)
            except ResponseTooLarge:
                await _close_quietly(upstream)
                await _close_quietly(client)
                self._record(
                    measure(
                        stream=True,
                        error="response_too_large",
                        stream_outcome="upstream_error",
                    )
                )
                return _error_response(
                    502,
                    "authorized upstream response exceeds the observation bound",
                    error_type="upstream_error",
                    code="upstream_response_too_large",
                )
            except httpx2.HTTPError as exc:
                await _close_quietly(upstream)
                await _close_quietly(client)
                self._record(
                    measure(stream=True, error=type(exc).__name__, stream_outcome="upstream_error")
                )
                return _error_response(
                    502,
                    "authorized upstream request failed",
                    error_type="upstream_error",
                    code=type(exc).__name__,
                )
            await _close_quietly(upstream)
            await _close_quietly(client)
            provider_usage = self._provider_usage(usage_from_body(content), request_id, upstream)
            self._record(
                measure(
                    stream=True,
                    response_body=content,
                    status_code=upstream.status_code,
                    provider_usage=provider_usage,
                    stream_outcome="error_response",
                )
            )
            response = Response(content=content, status_code=upstream.status_code)
            response.raw_headers = _downstream_raw_headers(
                upstream.headers, content_length=len(content)
            )
            return response

        observer = SseUsageObserver()
        state = {"response_bytes": 0, "finalized": False}

        async def finalize(outcome: str, error: str | None = None) -> None:
            if state["finalized"]:
                return
            state["finalized"] = True
            observer.finish()
            if outcome == "complete" and not observer.complete:
                # A response that was never iterated (or ended early) cannot
                # be reported as a successful completion.
                outcome = "incomplete"
            await _close_quietly(upstream)
            await _close_quietly(client)
            provider_usage = self._provider_usage(observer.usage, request_id, upstream)
            self._record(
                measure(
                    stream=True,
                    response_bytes=state["response_bytes"],
                    status_code=upstream.status_code,
                    provider_usage=provider_usage,
                    stream_outcome=outcome,
                    error=error or ("incomplete_stream" if outcome == "incomplete" else None),
                )
            )

        async def relay() -> AsyncIterator[bytes]:
            stream_started = time.monotonic()
            cancelled = False
            disconnected = False
            error: str | None = None
            try:
                async for chunk in upstream.aiter_bytes():
                    observer.feed(chunk)
                    state["response_bytes"] += len(chunk)
                    yield chunk
            except asyncio.CancelledError:
                cancelled = True
                raise
            except GeneratorExit:
                disconnected = True
                raise
            except httpx2.HTTPError as exc:
                error = type(exc).__name__
                raise
            finally:
                timing.streaming_ms = _elapsed_ms(stream_started)
                if cancelled:
                    outcome = "client_cancelled"
                elif disconnected:
                    outcome = "client_disconnected"
                elif error is not None:
                    outcome = "upstream_error"
                elif observer.complete:
                    outcome = "complete"
                else:
                    outcome = "incomplete"
                await finalize(outcome, error)
            if not observer.complete:
                # A clean upstream EOF without a terminal signal is still an
                # interruption: abort downstream instead of completing it.
                raise IncompleteStream

        response = _RelayStreamingResponse(
            relay(),
            status_code=upstream.status_code,
            headers={},
            cleanup=finalize,
        )
        response.raw_headers = _downstream_raw_headers(upstream.headers, content_length=None)
        return response

    async def _send_with_disconnect(
        self,
        client: httpx2.AsyncClient,
        upstream_request: httpx2.Request,
        request: Request,
    ) -> httpx2.Response:
        send = asyncio.create_task(client.send(upstream_request, stream=True))
        disconnect = asyncio.create_task(_wait_for_disconnect(request))
        try:
            done, _ = await asyncio.wait({send, disconnect}, return_when=asyncio.FIRST_COMPLETED)
            if send in done:
                return send.result()
            send.cancel()
            with contextlib.suppress(asyncio.CancelledError, httpx2.HTTPError):
                await send
            raise ClientDisconnected
        finally:
            disconnect.cancel()
            if not disconnect.done():
                with contextlib.suppress(asyncio.CancelledError):
                    await disconnect

    # -- optimization --------------------------------------------------------
    def _service_instance(self) -> AsepService:
        if self._service is None:
            assert self.config.workspace is not None
            self._service = AsepService(self.config.workspace, snapshot_blobs=True)
        return self._service

    async def _recovery_ready(self) -> bool:
        """Prove exact recovery once before any tool message is transformed.

        Unknown recovery capability preserves the original: it never
        transforms on the strength of snapshot retention alone.
        """
        if self._recovery_boundary is not None:
            return self._recovery_boundary.verified
        surface = self.config.recovery_surface or "unknown"
        async with self._optimize_lock:
            if self._recovery_boundary is None:
                try:
                    boundary = await verify_recovery_boundary(
                        self._service_instance(),
                        surface=surface,
                    )
                except Exception as exc:  # noqa: BLE001 - unknown capability preserves original
                    LOG.warning("recovery boundary unavailable: %s", type(exc).__name__)
                    boundary = RecoveryBoundary(
                        surface=surface, workspace_id="", verified=False, detail="probe_failed"
                    )
                self._recovery_boundary = boundary
                if not boundary.verified:
                    LOG.warning(
                        "optimization disabled: recovery boundary not verified (%s)",
                        boundary.detail,
                    )
        return self._recovery_boundary.verified

    async def _recovery_matches(self, ref: object, original: str) -> bool:
        """Revalidate exact recovery before exposing the reduced view."""
        if not isinstance(ref, str) or not ref:
            return False
        try:
            result = await asyncio.to_thread(self._service_instance().recover, ref)
        except Exception:  # noqa: BLE001 - uncertain recovery preserves original
            return False
        return result.status == "ok" and result.data == original.encode("utf-8")

    async def _optimize(
        self, payload: dict[str, Any], original: bytes, timing: _Timing
    ) -> tuple[bytes, int, int]:
        classification_started = time.monotonic()
        classification = classify_chat_request(payload)
        timing.classification_ms = _elapsed_ms(classification_started)
        if not classification.eligible:
            timing.optimization_ms = 0
            return original, 0, 0
        if not await self._recovery_ready():
            timing.optimization_ms = 0
            return original, 0, len(classification.eligible)
        before = copy.deepcopy(payload)
        messages = payload.get("messages")
        assert isinstance(messages, list)
        origins = tool_origin_index(messages)
        transformed: list[int] = []
        bypassed = 0
        optimization_started = time.monotonic()
        try:
            for index in classification.eligible:
                message = messages[index]
                assert isinstance(message, dict)
                content = message.get("content")
                if not isinstance(content, str) or already_transformed(content):
                    bypassed += 1
                    continue
                origin = origins.get(str(message.get("tool_call_id") or ""))
                status = observable_execution_status(content)
                if origin is None or status is None:
                    bypassed += 1
                    continue
                reply = await self._filter(
                    {
                        "tool": origin.function_name,
                        "command": origin.command,
                        "output": content,
                        "status": status.status,
                        "exit_code": status.exit_code,
                        "snapshot_original": True,
                    }
                )
                reduced = reply.get("output")
                if reply.get("action") != "transform" or not isinstance(reduced, str):
                    bypassed += 1
                    continue
                if not await self._recovery_matches(reply.get("recover_ref"), content):
                    bypassed += 1
                    continue
                message["content"] = reduced
                transformed.append(index)
        finally:
            timing.optimization_ms = _elapsed_ms(optimization_started)
        if not transformed:
            return original, 0, bypassed
        integrity = verify_optimized_request(before, payload, frozenset(transformed))
        if not integrity.ok:
            LOG.warning("intercepted request optimization discarded: %s", integrity.reason)
            return original, 0, bypassed + len(transformed)
        optimized = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return optimized, len(transformed), bypassed

    async def _filter(self, payload: dict[str, object]) -> dict[str, Any]:
        async with self._optimize_lock:
            try:
                reply = await asyncio.to_thread(
                    self._service_instance().filter_tool_output, payload
                )
            except Exception as exc:  # noqa: BLE001 - uncertain optimization preserves original
                LOG.warning("tool-output optimization unavailable: %s", type(exc).__name__)
                return {"action": "pass", "output": str(payload.get("output") or "")}
        return reply

    # -- measurement ---------------------------------------------------------
    def _provider_usage(
        self,
        usage: Mapping[str, object] | None,
        request_id: str,
        upstream: httpx2.Response,
    ) -> ProviderUsage | None:
        provider = urlsplit(self.config.upstream_url).netloc or "upstream"
        provider_request_id = _safe_id(upstream.headers.get("x-request-id")) or request_id
        # OpenAI-compatible transport does not establish identical token
        # semantics across providers: keep them UNKNOWN unless version-specific
        # evidence for this upstream says otherwise.
        return openai_provider_usage(
            usage,
            provider=provider,
            request_id=provider_request_id,
            attempt_id="1",
            semantics="unknown",
        )

    def _measurement(
        self,
        *,
        request_id: str,
        stream: bool,
        request_body: bytes,
        timing: _Timing,
        optimized: int,
        bypassed: int,
        original_request_bytes: int | None = None,
        response_body: bytes | None = None,
        response_bytes: int | None = None,
        status_code: int | None = None,
        provider_usage: ProviderUsage | None = None,
        stream_outcome: str | None = None,
        error: str | None = None,
    ) -> InterceptionMeasurement:
        measured_bytes = exact_bytes(response_body) if response_body is not None else response_bytes
        return InterceptionMeasurement(
            request_id=request_id,
            attempt_id="1",
            stream=stream,
            request_bytes=exact_bytes(request_body),
            request_token_estimate=estimate_tokens(exact_bytes(request_body)),
            original_request_bytes=original_request_bytes,
            original_request_token_estimate=(
                estimate_tokens(original_request_bytes)
                if original_request_bytes is not None
                else None
            ),
            response_bytes=measured_bytes,
            response_token_estimate=(
                estimate_tokens(measured_bytes) if measured_bytes is not None else None
            ),
            status_code=status_code,
            provider_usage=provider_usage,
            optimized_messages=optimized,
            bypassed_messages=bypassed,
            classification_ms=timing.classification_ms,
            optimization_ms=timing.optimization_ms,
            upstream_latency_ms=timing.upstream_latency_ms,
            streaming_ms=timing.streaming_ms,
            total_ms=timing.total_ms(),
            stream_outcome=stream_outcome,
            error=error,
        )

    def _record(self, measurement: InterceptionMeasurement) -> None:
        LOG.info(
            "intercept request_id=%s attempt=%s stream=%s status=%s request_bytes=%d "
            "response_bytes=%s provider_usage=%s optimized=%d bypassed=%d "
            "total_ms=%s outcome=%s error=%s",
            measurement.request_id,
            measurement.attempt_id,
            measurement.stream,
            measurement.status_code,
            measurement.request_bytes,
            measurement.response_bytes,
            "reported" if measurement.provider_usage else "unavailable",
            measurement.optimized_messages,
            measurement.bypassed_messages,
            measurement.total_ms,
            measurement.stream_outcome,
            measurement.error,
        )
        if self.config.record_path is None:
            return
        try:
            self.config.record_path.parent.mkdir(parents=True, exist_ok=True)
            with self.config.record_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(measurement.to_dict(), sort_keys=True) + "\n")
        except OSError as exc:
            LOG.warning("measurement record not written: %s", type(exc).__name__)


async def _wait_for_disconnect(request: Request) -> None:
    while True:
        message = await request.receive()
        if message["type"] == "http.disconnect":
            return


async def _close_quietly(resource: object) -> None:
    close = getattr(resource, "aclose", None)
    if close is None:
        return
    # Cleanup must not mask the cancellation or error already in flight.
    with contextlib.suppress(Exception, asyncio.CancelledError):
        await close()


async def _read_bounded(request: Request, limit: int) -> bytes | None:
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


_SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _safe_id(value: str | None) -> str | None:
    """Accept only bounded correlation identifiers; arbitrary text is dropped."""
    if not value or not _SAFE_ID.fullmatch(value):
        return None
    return value


def _safe_request_id(value: str | None) -> str:
    return _safe_id(value) or f"asep-{uuid.uuid4().hex}"


async def _read_response_bounded(response: httpx2.Response, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > limit:
            raise ResponseTooLarge
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_json_object(body: bytes) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def run_interceptor(config: InterceptorConfig) -> None:
    """Serve the interceptor in the foreground until interrupted."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    app = RequestInterceptor(config).app()
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        log_level="warning",
        access_log=False,
    )
