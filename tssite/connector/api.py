"""The public surface of `tssite.connector`: the MCP server and its tools."""

from tssite.connector.oauth import (
    READ_PROGRESS,
    WRITE_PROGRESS,
    WRITE_REMINDERS,
    Connection,
    TokenGrant,
    connections_for,
    disconnect,
    grant_for,
    oauth_enabled,
    registration_problem,
)
from tssite.connector.personal import PERSONAL, personal_tools
from tssite.connector.results import PUBLISHER, Json, plain, site_url
from tssite.connector.server import (
    ANONYMOUS,
    INSTRUCTIONS,
    PROTOCOL_VERSIONS,
    SERVER_INFO,
    Caller,
    enabled,
    handle,
    tool_listing,
)
from tssite.connector.tools import (
    TOOLS,
    TOOLS_BY_NAME,
    Tool,
    ToolError,
    ToolInput,
    make_tool,
    schedule_names,
)

__all__ = [
    "ANONYMOUS",
    "INSTRUCTIONS",
    "PERSONAL",
    "PROTOCOL_VERSIONS",
    "PUBLISHER",
    "READ_PROGRESS",
    "SERVER_INFO",
    "TOOLS",
    "TOOLS_BY_NAME",
    "WRITE_PROGRESS",
    "WRITE_REMINDERS",
    "Caller",
    "Connection",
    "Json",
    "TokenGrant",
    "Tool",
    "ToolError",
    "ToolInput",
    "connections_for",
    "disconnect",
    "enabled",
    "grant_for",
    "handle",
    "make_tool",
    "oauth_enabled",
    "personal_tools",
    "plain",
    "registration_problem",
    "schedule_names",
    "site_url",
    "tool_listing",
]
