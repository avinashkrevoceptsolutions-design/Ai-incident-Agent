import uuid

from app.graphs.IncidentState import IncidentState
from app.services.mcp_client import (
    get_github_tools,
    require_mcp_dict,
)


async def github_fix_agent(state: IncidentState):

    if state["approval_status"] != "APPROVED":
        return {
            "status": "github_change_blocked"
        }

    tools = await get_github_tools()

    tool_map = {
        tool.name: tool
        for tool in tools
    }

    required_tools = {
        "create_branch",
        "update_file",
        "create_pull_request",
    }
    missing_tools = required_tools - tool_map.keys()

    if missing_tools:
        raise RuntimeError(
            "GitHub write tools are unavailable: "
            f"{', '.join(sorted(missing_tools))}."
        )

    code_changes = state.get("code_changes", [])

    if not code_changes:
        raise RuntimeError(
            "No structured code changes were generated "
            "for the approved fix."
        )

    create_branch = tool_map["create_branch"]
    update_file = tool_map["update_file"]
    create_pull_request = tool_map[
        "create_pull_request"
    ]

    branch_name = (
        f"ai-incident/"
        f"{state['incident_id']}-fix-"
        f"{uuid.uuid4().hex[:8]}"
    )

    branch_result = require_mcp_dict(
        await create_branch.ainvoke(
            {
                "branch_name": branch_name
            }
        ),
        "create_branch",
    )

    if not branch_result.get("success"):
        raise RuntimeError(
            "Failed to create GitHub branch: "
            f"{branch_result.get('error', 'GitHub returned success=false.')}"
        )

    commit_sha = None

    for change in code_changes:

        result = require_mcp_dict(
            await update_file.ainvoke(
                {
                    "file_path": change["file_path"],
                    "content": change["new_content"],
                    "commit_message": (
                        f"Fix incident "
                        f"{state['incident_id']}"
                    ),
                    "branch": branch_name,
                }
            ),
            "update_file",
        )

        if not result.get("success"):
            raise RuntimeError(
                f"Failed to update "
                f"{change['file_path']}: "
                f"{result.get('error', 'GitHub returned success=false.')}"
            )

        commit_sha = result.get("commit_sha")

    pr_result = require_mcp_dict(
        await create_pull_request.ainvoke(
            {
                "title": (
                    f"Fix: {state.get('title', state['incident_id'])}"
                ),
                "body": f"""
## Incident

{state.get("incident_id", "")}

## Root Cause

{state.get("root_cause", "")}

## Proposed Fix

{state.get("proposed_fix", "")}

## Risk

{state.get("fix_risk", "")}

## Testing Plan

{state.get("testing_plan", "")}

## Human Approval

This change was approved through
the AI Incident Agent HITL workflow.
""",
                "head_branch": branch_name,
            }
        ),
        "create_pull_request",
    )

    if not pr_result.get("success"):
        raise RuntimeError(
            "Failed to create pull request: "
            f"{pr_result.get('error', 'GitHub returned success=false.')}"
        )

    return {
        "github_branch": branch_name,
        "github_commit_sha": commit_sha or "",
        "github_pr_number": pr_result["number"],
        "github_pr_url": pr_result["url"],
        "status": "pull_request_created",
    }