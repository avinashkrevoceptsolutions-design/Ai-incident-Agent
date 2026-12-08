import json
import sys
from pathlib import Path

from langchain_mcp_adapters.client import (  MultiServerMCPClient)


jira_server_path = Path(__file__).resolve().parents[2] / "mcp" / "jira_server.py"
github_server_path = Path(__file__).resolve().parents[2] / "mcp" / "github_server.py"


incident_mcp_client = MultiServerMCPClient(
    {
        "github": {
            "command": sys.executable,
            "args": [
                str(github_server_path)
            ],
            "transport": "stdio",
        },
        "jira": {
            "command": sys.executable,
            "args": [str(jira_server_path)],
            "transport": "stdio",
        },
    }
)



async def get_github_tools():
    return await incident_mcp_client.get_tools(server_name="github")


async def get_jira_tools():
    return await incident_mcp_client.get_tools(server_name="jira")


def decode_mcp_tool_result(result):
    """Decode a JSON MCP TextContent wrapper while preserving native results."""

    if not isinstance(result, list) or len(result) != 1:
        return result

    item = result[0]
    text = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
    if text is None:
        return result

    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return result
                                                                                                                                   

def require_mcp_dict(result, result_name):
    result = decode_mcp_tool_result(result)
    if not isinstance(result, dict):
        raise RuntimeError(
            f"MCP {result_name} returned an invalid response: {result!r}"
        )
    return result                                                                                                                         