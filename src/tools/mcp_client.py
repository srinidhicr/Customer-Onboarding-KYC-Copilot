"""MCP Client / Adapter layer for KYC Copilot using langchain-mcp-adapters.

Connects to the local FastMCP server (mcp_server/server.py) over local stdio transport.
Provides synchronous and asynchronous tool invocation interfaces for LangGraph worker agents.
"""

import asyncio
import json
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

try:
    from langchain_mcp_adapters.client import MultiServerMCPClient
    _HAS_MCP_ADAPTERS = True
except ImportError:
    MultiServerMCPClient = None  # type: ignore
    _HAS_MCP_ADAPTERS = False

from mcp_server.tools import (
    get_applicant_case as _direct_get_applicant_case,
    verify_document as _direct_verify_document,
    screen_risk_lists as _direct_screen_risk_lists,
)
from mcp_server.resources import get_policy_corpus_resource as _direct_get_policy_corpus_resource
from src.tools.tool_logging import log_mcp_event


_LOOP: Optional[asyncio.AbstractEventLoop] = None
_THREAD: Optional[threading.Thread] = None
_CLIENT: Optional[Any] = None
_LOCK = threading.Lock()

# Each MCP call starts the server over stdio, so the budget covers interpreter
# start plus the protocol handshake, not just tool execution.
MCP_CALL_TIMEOUT_SECONDS = 60


def _ensure_client_and_loop() -> tuple[Any, asyncio.AbstractEventLoop]:
    """Ensure dedicated background event loop and MCP client are initialized."""
    global _LOOP, _THREAD, _CLIENT
    if not _HAS_MCP_ADAPTERS:
        raise RuntimeError("langchain_mcp_adapters is not installed in this environment.")
    with _LOCK:
        if _LOOP is None or _THREAD is None or not _THREAD.is_alive():
            _LOOP = asyncio.new_event_loop()
            _THREAD = threading.Thread(
                target=_LOOP.run_forever, daemon=True, name="mcp-client-loop"
            )
            _THREAD.start()
            _CLIENT = MultiServerMCPClient({
                "kyc_copilot_server": {
                    "command": sys.executable,
                    "args": ["-m", "mcp_server.server"],
                    "transport": "stdio",
                }
            })
        return _CLIENT, _LOOP


def get_mcp_client() -> Any:
    """Get or initialize the singleton MultiServerMCPClient instance."""
    client, _ = _ensure_client_and_loop()
    return client


async def _ainvoke_tool(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Asynchronously discover and invoke an MCP tool through langchain-mcp-adapters."""
    tools = await get_mcp_client().get_tools()
    tool_map = {t.name: t for t in tools}

    if tool_name not in tool_map:
        raise ValueError(
            f"Tool '{tool_name}' not found on MCP server. Available tools: {list(tool_map.keys())}"
        )

    target_tool = tool_map[tool_name]
    raw_result = await target_tool.ainvoke(args)

    # langchain-mcp-adapters returns a list of content blocks or text block
    if isinstance(raw_result, list) and len(raw_result) > 0:
        first = raw_result[0]
        if isinstance(first, dict):
            text_val = first.get("text", "")
        else:
            text_val = getattr(first, "text", str(first))
        return json.loads(text_val)
    elif isinstance(raw_result, str):
        return json.loads(raw_result)
    elif isinstance(raw_result, dict):
        return raw_result
    return {"raw_result": str(raw_result)}


async def _aread_resource(uri: str = "kyc-policy://corpus") -> Dict[str, Any]:
    """Asynchronously read an MCP resource via client session."""
    client = get_mcp_client()
    async with client.session("kyc_copilot_server") as session:
        result = await session.read_resource(uri)
        if result and hasattr(result, "contents") and result.contents:
            first_content = result.contents[0]
            text = getattr(first_content, "text", "")
            return json.loads(text)
    return {}


from opentelemetry.trace import SpanKind
from src.observability.tracing import start_custom_span


def _call_direct_tool(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Fallback in-process tool invocation when running without langchain_mcp_adapters."""
    log_mcp_event(
        direction="client_to_server",
        tool_name=tool_name,
        payload=args,
    )
    if tool_name == "get_applicant_case":
        result = _direct_get_applicant_case(args.get("case_id", ""))
    elif tool_name == "verify_document":
        result = _direct_verify_document(
            args.get("document_type", ""), args.get("document_fields", {})
        )
    elif tool_name == "screen_risk_lists":
        result = _direct_screen_risk_lists(
            args.get("applicant_name", ""),
            args.get("country", ""),
            args.get("masked_identifier", ""),
        )
    else:
        raise ValueError(f"Unknown MCP tool: {tool_name}")
    
    log_mcp_event(
        direction="server_to_client",
        tool_name=tool_name,
        payload=result,
    )
    return result


def call_mcp_tool(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Synchronously invoke an MCP tool through langchain-mcp-adapters or direct fallback with tracing."""
    with start_custom_span(
        f"mcp.{tool_name}",
        attributes={"mcp.tool_name": tool_name, "mcp.args": args},
        kind=SpanKind.CLIENT,
    ):
        if not _HAS_MCP_ADAPTERS:
            return _call_direct_tool(tool_name, args)
        try:
            _, loop = _ensure_client_and_loop()
            future = asyncio.run_coroutine_threadsafe(_ainvoke_tool(tool_name, args), loop)
            return future.result(timeout=MCP_CALL_TIMEOUT_SECONDS)
        except Exception:
            # Fallback to direct tool call if stdio subprocess fails or hangs
            return _call_direct_tool(tool_name, args)


def call_mcp_resource(uri: str = "kyc-policy://corpus") -> Dict[str, Any]:
    """Synchronously read an MCP resource through langchain-mcp-adapters or direct fallback with tracing."""
    with start_custom_span(
        "mcp.read_resource",
        attributes={"mcp.resource_uri": uri},
        kind=SpanKind.CLIENT,
    ):
        if not _HAS_MCP_ADAPTERS:
            return _direct_get_policy_corpus_resource()
        try:
            _, loop = _ensure_client_and_loop()
            future = asyncio.run_coroutine_threadsafe(_aread_resource(uri), loop)
            return future.result(timeout=MCP_CALL_TIMEOUT_SECONDS)
        except Exception:
            return _direct_get_policy_corpus_resource()


# ─────────────────────────────────────────────────────────────────────────────
# Typed Helper Invocations for Worker Agents
# ─────────────────────────────────────────────────────────────────────────────

def mcp_get_applicant_case(case_id: str) -> Dict[str, Any]:
    """Invoke get_applicant_case tool via MCP client."""
    return call_mcp_tool("get_applicant_case", {"case_id": case_id})


def mcp_verify_document(document_type: str, document_fields: Dict[str, Any]) -> Dict[str, Any]:
    """Invoke verify_document tool via MCP client."""
    return call_mcp_tool(
        "verify_document",
        {"document_type": document_type, "document_fields": document_fields},
    )


def mcp_screen_risk_lists(
    applicant_name: str,
    country: Optional[str] = "",
    masked_identifier: Optional[str] = "",
) -> Dict[str, Any]:
    """Invoke screen_risk_lists tool via MCP client."""
    return call_mcp_tool(
        "screen_risk_lists",
        {
            "applicant_name": applicant_name,
            "country": country or "",
            "masked_identifier": masked_identifier or "",
        },
    )
