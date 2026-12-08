from app.graphs.IncidentState import IncidentState
from app.services.mcp_client import (
    decode_mcp_tool_result,
    get_github_tools,
)


async def test_result_agent( state: IncidentState):

    tools = await get_github_tools()
    tool_map = {
        tool.name: tool
        for tool in tools
    }
    get_test_run = tool_map["get_test_run"]

    result = decode_mcp_tool_result(
        await get_test_run.ainvoke(
            {
                "branch": state["github_branch"],
                "incident_id": state["incident_id"],
            }
        )
    )
    if not result.get("found"):
        return {
            "test_status": "WAITING",
            "status": "waiting_for_test_run",
        }

    if result["status"] != "completed":
        return {
            "test_status": "RUNNING",
            "test_run_id": str(result["run_id"]),
            "status": "tests_running",
        }
    conclusion = result["conclusion"]

    if conclusion == "success":

        return {
            "test_status": "PASSED",
            "test_run_id": str(result["run_id"]),
            "test_summary": "All tests passed.",
            "status": "tests_passed",
        }

    return {
        "test_status": "FAILED",
        "test_run_id": str(result["run_id"]),
        "test_summary": (
            "Automated tests failed."
        ),
        "status": "tests_failed",
    }