from app.graphs.IncidentState import IncidentState
from app.services.mcp_client import (
    decode_mcp_tool_result,
    get_github_tools,
)
from app.services.llm import llm


async def test_failure_agent( state: IncidentState):

    tools = await get_github_tools()

    tool_map = {
        tool.name: tool
        for tool in tools
    }

    get_test_logs = tool_map[
        "get_test_logs"
    ]

    logs_result = decode_mcp_tool_result(
        await get_test_logs.ainvoke(
            {"run_id": int(state["test_run_id"])}
        )
    )
    if isinstance(logs_result, dict) and logs_result.get("error"):
        raise RuntimeError(logs_result["error"])
    logs = (
        logs_result.get("logs", "")
        if isinstance(logs_result, dict)
        else str(logs_result)
    )

    prompt = f"""
You are a Software Test Failure Analysis Agent.

Incident:
{state["incident_id"]}

Original Root Cause:
{state["root_cause"]}

Proposed Fix:
{state["proposed_fix"]}

Test Attempt:
{state["test_attempt"]}

Test Logs:
{logs}

Analyze the test failure.

Identify:

1. Failed test
2. Error message
3. Failure location
4. Likely technical cause
5. Whether the failure is related to
   the AI-generated fix
6. What should be changed
7. Whether another code change is required

Rules:

- Do not invent test output.
- Do not assume tests passed.
- Use only supplied evidence.
- Do not modify code.
"""

    response = await llm.ainvoke(prompt)

    return {
        "test_failures": response.content,
        "test_logs": logs,
        "status": "test_failure_analyzed",
    }