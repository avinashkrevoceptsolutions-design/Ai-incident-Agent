from app.graphs.IncidentState import IncidentState
from app.services.mcp_client import (
    decode_mcp_tool_result,
    get_github_tools,
)


async def testing_agent(state: IncidentState):

    tools = await get_github_tools()

    tool_map = {
        tool.name: tool
        for tool in tools
    }

    run_tests = tool_map["run_tests"]

    result = decode_mcp_tool_result(
        await run_tests.ainvoke(
            {
                "branch": state["github_branch"],
                "incident_id": state["incident_id"],
            }
        )
    )

    if not result.get("success"):
        return {
            "test_status": "TRIGGER_FAILED",
            "test_summary": str(result),
            "status": "testing_trigger_failed",
        }

    return {
        "test_status": "RUNNING",
        "test_summary": "Tests have been triggered.",
        "test_attempt": (
            state["test_attempt"] + 1
        ),
        "status": "tests_running",
    }