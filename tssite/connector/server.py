"""The small part of MCP the connector needs, over JSON-RPC 2.0 (spec 53).

Streamable HTTP, stateless: each POST carries one JSON-RPC message and gets one
JSON answer (no server-sent events, no session). Methods: `initialize`,
`notifications/initialized` (and any other notification: no answer),
`ping`, `tools/list` and `tools/call`. Personal tools (spec 76) join the list
only for a request that carries a valid OAuth token.
"""

import json
import logging
import time
from dataclasses import dataclass, field

from django.conf import settings
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from tssite.connector.results import Json
from tssite.connector.tools import TOOLS, TOOLS_BY_NAME, Tool, ToolError

logger = logging.getLogger("tssite.connector")

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "tanach-study", "title": "Tanach Study", "version": "1.0.0"}
INSTRUCTIONS = (
    "Tanach Study (tanachstudy.com) has free audio and video classes on all of "
    "Tanach, Mishna and Daf Yomi. Use these tools to find a class, a perek, or "
    "today's learning. Always give the teacher's name and the tanachstudy.com "
    "link from the result, and list Sephardic teachers first as the results do."
)

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


class _Message(BaseModel):
    model_config = ConfigDict(extra="ignore")

    jsonrpc: str
    method: str
    id: int | str | None = None
    params: dict[str, JsonValue] | None = None


class _Call(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    arguments: dict[str, JsonValue] | None = None


@dataclass(frozen=True)
class Caller:
    """Who is calling: nobody in particular (read-only tools) or a learner who
    connected their account (personal tools, spec 76)."""

    extra_tools: tuple[Tool, ...] = field(default_factory=tuple)

    def tools(self) -> tuple[Tool, ...]:
        return TOOLS + self.extra_tools

    def tool(self, name: str) -> Tool | None:
        for tool in self.extra_tools:
            if tool.name == name:
                return tool
        return TOOLS_BY_NAME.get(name)


ANONYMOUS = Caller()


def _error(message_id: int | str | None, code: int, text: str) -> Json:
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "error": {"code": code, "message": text},
    }


def _result(message_id: int | str | None, result: Json) -> Json:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def tool_listing(tool: Tool) -> Json:
    schema: Json = dict(tool.input.model_json_schema())
    schema.pop("title", None)
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": schema,
        "annotations": {
            "readOnlyHint": tool.read_only,
            "openWorldHint": False,
        },
    }


def _initialize(params: dict[str, JsonValue] | None) -> Json:
    asked = params.get("protocolVersion") if params else None
    version = (
        asked
        if isinstance(asked, str) and asked in PROTOCOL_VERSIONS
        else PROTOCOL_VERSIONS[0]
    )
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": SERVER_INFO,
        "instructions": INSTRUCTIONS,
    }


def _call(caller: Caller, params: dict[str, JsonValue] | None) -> Json:
    call = _Call.model_validate(params or {})
    tool = caller.tool(call.name)
    if tool is None:
        raise KeyError(call.name)
    args = tool.input.model_validate(call.arguments or {})
    started = time.monotonic()
    try:
        output = tool.run(args)
    except ToolError as error:
        return {"content": [{"type": "text", "text": str(error)}], "isError": True}
    finally:
        # Only the tool's name and how long it took: no arguments, no person
        logger.info(
            "connector tool %s %.0f ms", tool.name, (time.monotonic() - started) * 1000
        )
    return {
        "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}],
        "structuredContent": output,
        "isError": False,
    }


def handle(body: bytes, caller: Caller = ANONYMOUS) -> Json | None:
    """One JSON-RPC message in, its answer out (None for a notification)."""
    try:
        raw = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return _error(None, PARSE_ERROR, "parse error")
    if not isinstance(raw, dict):
        return _error(None, INVALID_REQUEST, "send one JSON-RPC message per request")
    try:
        message = _Message.model_validate(raw)
    except ValidationError:
        return _error(None, INVALID_REQUEST, "invalid request")
    if message.jsonrpc != "2.0":
        return _error(message.id, INVALID_REQUEST, "jsonrpc must be 2.0")
    if "id" not in raw:
        return None  # a notification (e.g. notifications/initialized)
    if message.method == "initialize":
        return _result(message.id, _initialize(message.params))
    if message.method == "ping":
        return _result(message.id, {})
    if message.method == "tools/list":
        return _result(message.id, {"tools": [tool_listing(t) for t in caller.tools()]})
    if message.method == "tools/call":
        try:
            return _result(message.id, _call(caller, message.params))
        except KeyError as error:
            return _error(message.id, INVALID_PARAMS, f"unknown tool {error}")
        except ValidationError as error:
            fields = ", ".join(
                ".".join(str(p) for p in e["loc"]) for e in error.errors()
            )
            return _error(message.id, INVALID_PARAMS, f"invalid arguments: {fields}")
    return _error(message.id, METHOD_NOT_FOUND, f"unknown method {message.method}")


def enabled() -> bool:
    return bool(settings.CONNECTOR_ENABLED)
