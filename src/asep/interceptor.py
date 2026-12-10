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
import contextlib
import copy
import json
import logging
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
from starlette.requests import Request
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
DEFAULT_MAX_REQUEST_BYTES = 32 * 1024 * 1024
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
# describe the wire framing httpx already decoded; forwarding them would lie.
_RESPONSE_DROP = _HOP_BY_HOP | {"content-length", "content-encoding"}


class ClientDisconnected(Exception):
    """The requesting client went away before an upstream reply arrived."""


@dataclass(frozen=True)
class InterceptorConfig:
    upstream_url: str
    host: str = "127.0.0.1"
    port: int = 8765
    workspace: Path | None = None
    optimize: bool = False
    record_path: Path | None = None
    timeout_seconds: float = 60.0
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES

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
        if self.timeout_seconds <= 0:
            raise ValueError("timeout must be positive")
        if self.max_request_bytes <= 0:
            raise ValueError("max_request_bytes must be positive")
        if self.optimize:
            if self.workspace is None:
                raise ValueError("optimization requires an authorized workspace")
            if not self.workspace.is_dir():
                raise ValueError(f"workspace is not a directory: {self.workspace}")


def _error_body(message: str, *, error_type: str, code: str) -> dict[str, object]:
    return {"error": {"message": message, "type": error_type, "code": code}}


def _error_response(status_code: int, message: str, *, error_type: str, code: str) -> Response:
    return Response(
        json.dumps(_error_body(message, error_type=error_type, code=code)),
        status_code=status_code,
        media_type="application/json",
    )


def _upstream_request_headers(request: Request) -> dict[str, str]:
    headers: dict[str, str] = {}
    for key, value in request.headers.items():
        if key.lower() in _REQUEST_DROP:
            continue
        headers[key] = value
    return headers


def _downstream_response_headers(headers: httpx2.Headers) -> dict[str, str]:
    forwarded: dict[str, str] = {}
    for key, value in headers.multi_items():
        if key.lower() in _RESPONSE_DROP:
            continue
        forwarded[key] = value
    return forwarded


class SseUsageObserver:
    """Passive SSE reader: forwards every byte, remembers only provider usage.

    It never rewrites chunks and keeps bounded state. If a line exceeds the
    bound, observation stops and usage stays unavailable for that response.
    """

    def __init__(self, max_line_bytes: int = DEFAULT_MAX_SSE_LINE_BYTES) -> None:
        self._buffer = b""
        self._max_line_bytes = max_line_bytes
        self._usage: Mapping[str, object] | None = None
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
        if not data or data == b"[DONE]":
            return
        try:
            parsed = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        if isinstance(parsed, Mapping):
            usage = parsed.get("usage")
            if isinstance(usage, Mapping):
                self._usage = usage

    @property
    def usage(self) -> Mapping[str, object] | None:
        return self._usage


class _RelayStreamingResponse(StreamingResponse):
    """StreamingResponse that also cleans up if the stream is never iterated."""

    def __init__(
        self,
        content: AsyncIterator[bytes],
        *,
        status_code: int,
        headers: Mapping[str, str],
        cleanup: Callable[[str | None], Awaitable[None]],
    ) -> None:
        super().__init__(content, status_code=status_code, headers=headers)
        self._cleanup = cleanup

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except asyncio.CancelledError:
            await self._cleanup("client_cancelled")
            raise
        except OSError:
            await self._cleanup("client_disconnected")
            raise
        except BaseException:
            await self._cleanup("stream_aborted")
            raise
        else:
            await self._cleanup(None)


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
                read=None,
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
        body = await _read_bounded(request, self.config.max_request_bytes)
        if body is None:
            return _error_response(
                413,
                "request exceeds the configured interception bound",
                error_type="invalid_request_error",
                code="request_too_large",
            )
        request_id = _bounded_id(request.headers.get("x-request-id")) or (
            f"asep-{uuid.uuid4().hex}"
        )
        parsed = _parse_json_object(body)
        stream = bool(parsed.get("stream")) if parsed is not None else False
        optimized = 0
        bypassed = 0
        forward_body = body
        if self.config.optimize and parsed is not None:
            forward_body, optimized, bypassed = await self._optimize(parsed, body)
        original_request_bytes = exact_bytes(body)
        started = time.monotonic()
        try:
            if stream:
                return await self._forward_streaming(
                    request,
                    forward_body,
                    request_id=request_id,
                    original_request_bytes=original_request_bytes,
                    started=started,
                    optimized=optimized,
                    bypassed=bypassed,
                )
            return await self._forward_once(
                request,
                forward_body,
                request_id=request_id,
                original_request_bytes=original_request_bytes,
                started=started,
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
                    started=started,
                    optimized=optimized,
                    bypassed=bypassed,
                    error="client_disconnected",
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
        started: float,
        optimized: int,
        bypassed: int,
    ) -> Response:
        headers = _upstream_request_headers(request)

        def measure(**fields: Any) -> InterceptionMeasurement:
            return self._measurement(
                request_id=request_id,
                request_body=body,
                original_request_bytes=original_request_bytes,
                started=started,
                optimized=optimized,
                bypassed=bypassed,
                **fields,
            )

        async with self._client(streaming=False) as client:
            try:
                upstream = await self._post_with_disconnect(client, request, body, headers)
            except httpx2.HTTPError as exc:
                self._record(measure(stream=False, error=type(exc).__name__))
                return _error_response(
                    502,
                    "authorized upstream request failed",
                    error_type="upstream_error",
                    code=type(exc).__name__,
                )
            content = upstream.content
            provider_usage = self._provider_usage(usage_from_body(content), request_id, upstream)
            self._record(
                measure(
                    stream=False,
                    response_body=content,
                    status_code=upstream.status_code,
                    provider_usage=provider_usage,
                )
            )
            return Response(
                content=content,
                status_code=upstream.status_code,
                headers=_downstream_response_headers(upstream.headers),
            )

    async def _forward_streaming(
        self,
        request: Request,
        body: bytes,
        *,
        request_id: str,
        original_request_bytes: int,
        started: float,
        optimized: int,
        bypassed: int,
    ) -> Response:
        headers = _upstream_request_headers(request)

        def measure(**fields: Any) -> InterceptionMeasurement:
            return self._measurement(
                request_id=request_id,
                request_body=body,
                original_request_bytes=original_request_bytes,
                started=started,
                optimized=optimized,
                bypassed=bypassed,
                **fields,
            )

        client = self._client(streaming=True)
        upstream_request = client.build_request(
            "POST", self.config.upstream_url, content=body, headers=headers
        )
        try:
            upstream = await self._send_with_disconnect(client, upstream_request, request)
        except ClientDisconnected:
            await _close_quietly(client)
            raise
        except httpx2.HTTPError as exc:
            await _close_quietly(client)
            self._record(measure(stream=True, error=type(exc).__name__))
            return _error_response(
                502,
                "authorized upstream request failed",
                error_type="upstream_error",
                code=type(exc).__name__,
            )
        if upstream.status_code >= 400:
            # Error envelopes are ordinary JSON even for streaming requests:
            # relay status, headers and body exactly instead of a fake stream.
            try:
                content = await upstream.aread()
            except httpx2.HTTPError as exc:
                await _close_quietly(upstream)
                await _close_quietly(client)
                self._record(measure(stream=True, error=type(exc).__name__))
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
                )
            )
            return Response(
                content=content,
                status_code=upstream.status_code,
                headers=_downstream_response_headers(upstream.headers),
            )

        observer = SseUsageObserver()
        state = {"response_bytes": 0, "finalized": False}

        async def finalize(error: str | None) -> None:
            if state["finalized"]:
                return
            state["finalized"] = True
            observer.finish()
            await _close_quietly(upstream)
            await _close_quietly(client)
            provider_usage = self._provider_usage(observer.usage, request_id, upstream)
            self._record(
                measure(
                    stream=True,
                    response_bytes=state["response_bytes"],
                    status_code=upstream.status_code,
                    provider_usage=provider_usage,
                    error=error,
                )
            )

        async def relay() -> AsyncIterator[bytes]:
            cancelled = False
            error: str | None = None
            try:
                async for chunk in upstream.aiter_bytes():
                    observer.feed(chunk)
                    state["response_bytes"] += len(chunk)
                    yield chunk
            except asyncio.CancelledError:
                cancelled = True
                raise
            except httpx2.HTTPError as exc:
                error = type(exc).__name__
            finally:
                await finalize("client_cancelled" if cancelled else error)

        return _RelayStreamingResponse(
            relay(),
            status_code=upstream.status_code,
            headers=_downstream_response_headers(upstream.headers),
            cleanup=finalize,
        )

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

    async def _post_with_disconnect(
        self,
        client: httpx2.AsyncClient,
        request: Request,
        body: bytes,
        headers: Mapping[str, str],
    ) -> httpx2.Response:
        post = asyncio.create_task(
            client.post(self.config.upstream_url, content=body, headers=dict(headers))
        )
        disconnect = asyncio.create_task(_wait_for_disconnect(request))
        try:
            done, _ = await asyncio.wait({post, disconnect}, return_when=asyncio.FIRST_COMPLETED)
            if post in done:
                return post.result()
            post.cancel()
            with contextlib.suppress(asyncio.CancelledError, httpx2.HTTPError):
                await post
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

    async def _optimize(self, payload: dict[str, Any], original: bytes) -> tuple[bytes, int, int]:
        classification = classify_chat_request(payload)
        if not classification.eligible:
            return original, 0, 0
        before = copy.deepcopy(payload)
        messages = payload.get("messages")
        assert isinstance(messages, list)
        origins = tool_origin_index(messages)
        transformed: list[int] = []
        bypassed = 0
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
            message["content"] = reduced
            transformed.append(index)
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
        provider_request_id = _bounded_id(upstream.headers.get("x-request-id")) or request_id
        return openai_provider_usage(
            usage, provider=provider, request_id=provider_request_id, attempt_id="1"
        )

    def _measurement(
        self,
        *,
        request_id: str,
        stream: bool,
        request_body: bytes,
        started: float,
        optimized: int,
        bypassed: int,
        original_request_bytes: int | None = None,
        response_body: bytes | None = None,
        response_bytes: int | None = None,
        status_code: int | None = None,
        provider_usage: ProviderUsage | None = None,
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
            duration_ms=int((time.monotonic() - started) * 1000),
            error=error,
        )

    def _record(self, measurement: InterceptionMeasurement) -> None:
        LOG.info(
            "intercept request_id=%s attempt=%s stream=%s status=%s request_bytes=%d "
            "response_bytes=%s provider_usage=%s optimized=%d bypassed=%d duration_ms=%s error=%s",
            measurement.request_id,
            measurement.attempt_id,
            measurement.stream,
            measurement.status_code,
            measurement.request_bytes,
            measurement.response_bytes,
            "reported" if measurement.provider_usage else "unavailable",
            measurement.optimized_messages,
            measurement.bypassed_messages,
            measurement.duration_ms,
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


def _bounded_id(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = "".join(ch for ch in value if ch.isprintable() and ch not in "\r\n")
    return cleaned[:128] or None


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
