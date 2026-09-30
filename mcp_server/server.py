"""FastMCP Server for KYC Copilot.

Exposes 3 MCP tools:
  - get_applicant_case
  - verify_document
  - screen_risk_lists
And 1 MCP resource:
  - kyc-policy://corpus
"""

import json
import logging
import os
import warnings
from typing import Any, Dict, Optional
from mcp.server.fastmcp import FastMCP

os.environ["TOKENIZERS_PARALLELISM"] = "false"
warnings.filterwarnings("ignore")
logging.getLogger("mcp").setLevel(logging.WARNING)

# Initialize FastMCP Server
mcp = FastMCP("KYC Copilot MCP Server", log_level="WARNING")
from mcp_server.tools import (
    get_applicant_case as _get_applicant_case,
    verify_document as _verify_document,
    screen_risk_lists as _screen_risk_lists,
)
from mcp_server.resources import get_policy_corpus_resource as _get_policy_corpus_resource
from src.tools.tool_logging import log_mcp_event

# Initialize FastMCP Server
mcp = FastMCP("KYC Copilot MCP Server")


@mcp.tool()
def get_applicant_case(case_id: str) -> str:
    """Retrieve synthetic onboarding applicant data by case_id (e.g. 'CASE-001').

    Returns a JSON string of normalized applicant data.
    """
    log_mcp_event(
        direction="client_to_server",
        tool_name="get_applicant_case",
        payload={"case_id": case_id},
    )
    result = _get_applicant_case(case_id)
    log_mcp_event(
        direction="server_to_client",
        tool_name="get_applicant_case",
        payload={"result_case_id": result.get("case_id"), "status": "found"},
    )
    return json.dumps(result, indent=2)


@mcp.tool()
def verify_document(document_type: str, document_fields: Dict[str, Any]) -> str:
    """Perform deterministic policy verification on document fields.

    Args:
        document_type: Document category (e.g. PASSPORT, UTILITY_BILL).
        document_fields: Dict containing is_expired, expiry_date, date_issued, etc.
    """
    log_mcp_event(
        direction="client_to_server",
        tool_name="verify_document",
        payload={"document_type": document_type, "document_fields": document_fields},
    )
    result = _verify_document(document_type, document_fields)
    log_mcp_event(
        direction="server_to_client",
        tool_name="verify_document",
        payload=result,
    )
    return json.dumps(result, indent=2)


@mcp.tool()
def screen_risk_lists(
    applicant_name: str,
    country: Optional[str] = "",
    masked_identifier: Optional[str] = "",
) -> str:
    """Screen an applicant against synthetic PEP and sanctions watchlists.

    Args:
        applicant_name: Full name of the applicant.
        country: Optional nationality/country.
        masked_identifier: Optional masked document number for audit.
    """
    log_mcp_event(
        direction="client_to_server",
        tool_name="screen_risk_lists",
        payload={
            "applicant_name": applicant_name,
            "country": country,
            "masked_identifier": masked_identifier,
        },
    )
    result = _screen_risk_lists(applicant_name, country, masked_identifier)
    log_mcp_event(
        direction="server_to_client",
        tool_name="screen_risk_lists",
        payload={
            "applicant_name": applicant_name,
            "pep_match": result.get("pep_match"),
            "sanctions_match": result.get("sanctions_match"),
            "risk_rating": result.get("risk_rating"),
        },
    )
    return json.dumps(result, indent=2)


@mcp.resource("kyc-policy://corpus")
def policy_corpus_resource() -> str:
    """Resource returning metadata about the synthetic KYC policy corpus."""
    return json.dumps(_get_policy_corpus_resource(), indent=2)


if __name__ == "__main__":
    mcp.run()
