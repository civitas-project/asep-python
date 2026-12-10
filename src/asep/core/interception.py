"""Pure policy for the optional request-interception surface (ARCH §7.4).

No HTTP, no I/O, no credentials. The policy classifies an OpenAI-compatible
Chat Completions payload, identifies protected information and eligible tool
results, extracts only observable execution identity, and verifies that an
optimized request changed nothing except the content of authorized tool
messages.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from asep.core.optimization import MARKER

PROTECTED_ROLES = frozenset({"system", "developer", "user", "assistant"})
TOOL_ROLE = "tool"
_TOOL_MESSAGE_FIELDS = frozenset({"role", "tool_call_id", "name", "content"})

_EXIT_CODE_PATTERNS = (
    re.compile(r"<exit[_-]?code>\s*(-?\d+)\s*</exit[_-]?code>", re.IGNORECASE),
    re.compile(r"\bexit[\s_-]*code\b\s*[:=]\s*(-?\d+)", re.IGNORECASE),
    re.compile(r"\[exit\s+code\s+(-?\d+)\]", re.IGNORECASE),
)


@dataclass(frozen=True)
class ChatRequestClassification:
    message_count: int
    eligible: tuple[int, ...]
    protected: tuple[int, ...]
    unsupported: tuple[str, ...]


def _as_mapping(value: object) -> Mapping[str, object] | None:
    return value if isinstance(value, Mapping) else None


def classify_chat_request(payload: Mapping[str, object]) -> ChatRequestClassification:
    """Classify messages: only text tool results are eligible for reduction.

    System/developer instructions, user constraints, assistant history and
    tool schemas are protected. Tool messages with non-text content or no
    correlation identity are protected and reported as unsupported.
    """
    raw_messages = payload.get("messages")
    if not isinstance(raw_messages, list):
        return ChatRequestClassification(0, (), (), ("messages:missing_or_not_a_list",))
    eligible: list[int] = []
    protected: list[int] = []
    unsupported: list[str] = []
    for index, raw in enumerate(raw_messages):
        message = _as_mapping(raw)
        if message is None:
            protected.append(index)
            unsupported.append(f"message[{index}]:not_an_object")
            continue
        if message.get("role") != TOOL_ROLE:
            protected.append(index)
            continue
        content = message.get("content")
        tool_call_id = message.get("tool_call_id")
        if not isinstance(content, str) or not content:
            protected.append(index)
            unsupported.append(f"message[{index}]:tool_content_not_text")
            continue
        if not isinstance(tool_call_id, str) or not tool_call_id:
            protected.append(index)
            unsupported.append(f"message[{index}]:tool_call_id_missing")
            continue
        eligible.append(index)
    return ChatRequestClassification(
        message_count=len(raw_messages),
        eligible=tuple(eligible),
        protected=tuple(protected),
        unsupported=tuple(unsupported),
    )


@dataclass(frozen=True)
class ToolOrigin:
    """Observable identity of the assistant tool call a result belongs to."""

    tool_call_id: str
    function_name: str
    command: str


def tool_origin_index(messages: Sequence[object]) -> dict[str, ToolOrigin]:
    """Map tool_call_id to its assistant-declared function identity.

    Only assistant messages are read, and only to classify the matching tool
    result; they are never modified.
    """
    origins: dict[str, ToolOrigin] = {}
    for raw in messages:
        message = _as_mapping(raw)
        if message is None or message.get("role") != "assistant":
            continue
        calls = message.get("tool_calls")
        if not isinstance(calls, list):
            continue
        for raw_call in calls:
            call = _as_mapping(raw_call)
            if call is None:
                continue
            call_id = call.get("id")
            function = _as_mapping(call.get("function"))
            if not isinstance(call_id, str) or not call_id or function is None:
                continue
            name = function.get("name")
            command = _command_from_arguments(function.get("arguments"))
            origins[call_id] = ToolOrigin(
                tool_call_id=call_id,
                function_name=name if isinstance(name, str) and name else "tool",
                command=command,
            )
    return origins


def _command_from_arguments(arguments: object) -> str:
    if not isinstance(arguments, str):
        return ""
    try:
        parsed = json.loads(arguments)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    if not isinstance(parsed, Mapping):
        return ""
    for key in ("command", "cmd", "script"):
        value = parsed.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


@dataclass(frozen=True)
class ExecutionStatus:
    status: str  # success | failure
    exit_code: int


def observable_execution_status(content: str) -> ExecutionStatus | None:
    """Status only when the tool result itself carries explicit evidence.

    Absent evidence returns ``None``: the caller preserves the original
    instead of guessing that the tool succeeded.
    """
    parsed: object = None
    try:
        parsed = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        parsed = None
    envelope = _as_mapping(parsed)
    if envelope is not None:
        for key in ("exit_code", "exitCode"):
            value = envelope.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                return ExecutionStatus("success" if value == 0 else "failure", value)
    for pattern in _EXIT_CODE_PATTERNS:
        match = pattern.search(content)
        if match:
            code = int(match.group(1))
            return ExecutionStatus("success" if code == 0 else "failure", code)
    return None


def already_transformed(content: str) -> bool:
    """Idempotence guard shared with the tool-interception surface."""
    return content.startswith(MARKER)


@dataclass(frozen=True)
class IntegrityResult:
    ok: bool
    reason: str = ""


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=repr)


def verify_optimized_request(
    before: Mapping[str, object],
    after: Mapping[str, object],
    transformed: frozenset[int],
) -> IntegrityResult:
    """Independent check that only authorized tool-message content changed."""
    if set(before) != set(after):
        return IntegrityResult(False, "top_level_keys_changed")
    for key in before:
        if key == "messages":
            continue
        if _canonical(before[key]) != _canonical(after[key]):
            return IntegrityResult(False, f"top_level_field_changed:{key}")
    before_messages = before.get("messages")
    after_messages = after.get("messages")
    if not isinstance(before_messages, list) or not isinstance(after_messages, list):
        return IntegrityResult(False, "messages_not_a_list")
    if len(before_messages) != len(after_messages):
        return IntegrityResult(False, "message_count_changed")
    for index, (raw_before, raw_after) in enumerate(
        zip(before_messages, after_messages, strict=True)
    ):
        if index not in transformed:
            if _canonical(raw_before) != _canonical(raw_after):
                return IntegrityResult(False, f"unauthorized_message_changed:{index}")
            continue
        message_before = _as_mapping(raw_before)
        message_after = _as_mapping(raw_after)
        if message_before is None or message_after is None:
            return IntegrityResult(False, f"message_shape_invalid:{index}")
        if message_before.get("role") != TOOL_ROLE or message_after.get("role") != TOOL_ROLE:
            return IntegrityResult(False, f"non_tool_message_transformed:{index}")
        if set(message_before) != set(message_after):
            return IntegrityResult(False, f"tool_message_fields_changed:{index}")
        for field_name in _TOOL_MESSAGE_FIELDS - {"content"}:
            if message_before.get(field_name) != message_after.get(field_name):
                return IntegrityResult(False, f"tool_identity_changed:{index}:{field_name}")
        content_before = message_before.get("content")
        content_after = message_after.get("content")
        if not isinstance(content_after, str) or not content_after.startswith(MARKER):
            return IntegrityResult(False, f"unmarked_transform:{index}")
        if content_before == content_after:
            return IntegrityResult(False, f"transform_without_reduction:{index}")
    return IntegrityResult(True)
