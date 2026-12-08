import os

from app.graphs.IncidentState import IncidentState
from app.services.logger import logger
from app.services.mcp_client import (
    get_jira_tools,
    require_mcp_dict,
)


def _safe_error(error: Exception) -> str:
    message = str(error) or type(error).__name__
    for name in ("JIRA_EMAIL", "JIRA_API_TOKEN"):
        secret = os.getenv(name)
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def _incident_description(state: IncidentState) -> str:
    return f"""Incident ID: {state["incident_id"]}
Title: {state.get("title", "")}
Severity: {state.get("severity", "")}
Service: {state.get("service", "")}
Environment: {state.get("environment", "")}

Incident Description:
{state.get("description", "")}

Root Cause:
{state.get("root_cause") or "Root cause not available"}

Root Cause Evidence:
{state.get("root_cause_evidence", "")}

Proposed Fix:
{state.get("proposed_fix") or "Fix not available"}


Fix Reason:
{state.get("fix_reason", "")}

Fix Risk:
{state.get("fix_risk", "")}

Human Approval:
{state.get("approval_status", "PENDING")}

Testing Plan:
{state.get("testing_plan", "")}

Test Status:
{state.get("test_status") or "UNKNOWN"}

Test Summary:
{state.get("test_summary", "")}

GitHub Branch:
{state.get("github_branch", "")}

GitHub Pull Request:
{state.get("github_pr_url", "")}
"""


async def jira_agent(state: IncidentState):
    """Create the incident ticket once, then update it with investigation results."""

    incident_id = state["incident_id"]
    issue_key = state.get("jira_issue_key")

    try:
        tools = await get_jira_tools()
        tool_map = {tool.name: tool for tool in tools}

        if issue_key:
            update_incident = tool_map.get("update_incident")
            add_comment = tool_map.get("add_incident_comment")
            if update_incident is None or add_comment is None:
                raise RuntimeError(
                    "Jira MCP update and comment tools are unavailable."
                )

            description = _incident_description(state)
            update_result = require_mcp_dict(
                await update_incident.ainvoke(
                    {
                        "issue_key": issue_key,
                        "description": description,
                    }
                ),
                "update_incident",
            )
            if update_result.get("error") or not update_result.get("success"):
                raise RuntimeError(
                    update_result.get("error")
                    or "Jira returned success=false while updating the issue."
                )

            comment_result = require_mcp_dict(
                await add_comment.ainvoke(
                    {
                        "issue_key": issue_key,
                        "comment": (
                            f"AI incident update for {incident_id}\n\n"
                            f"Test status: "
                            f"{state.get('test_status') or 'UNKNOWN'}\n"
                            f"Test summary: "
                            f"{state.get('test_summary') or 'Not available'}\n"
                            f"Testing plan: "
                            f"{state.get('testing_plan') or 'Not available'}"
                        ),
                    }
                ),
                "add_incident_comment",
            )
            if comment_result.get("error") or not comment_result.get("success"):
                raise RuntimeError(
                    comment_result.get("error")
                    or "Jira returned success=false while adding a comment."
                )

            issue_url = update_result.get("issue_url") or state.get("jira_url")
            logger.info("Jira update successful: %s", issue_key)
            return {
                "jira_status": "UPDATED",
                "jira_issue_key": issue_key,
                "jira_url": issue_url,
                "jira_ticket": issue_key,
                "jira_error": None,
            }

        create_incident = tool_map.get("create_incident")
        if create_incident is None:
            raise RuntimeError("Jira MCP create_incident tool is unavailable.")

        result = require_mcp_dict(
            await create_incident.ainvoke(
                {
                    "incident_id": incident_id,
                    "summary": state.get("title") or incident_id,
                    "description": _incident_description(state),
                    "severity": state.get("severity", "medium"),
                    "service": state.get("service", "unknown"),
                    "environment": state.get("environment", "production"),
                }
            ),
            "create_incident",
        )
        if result.get("error") or not result.get("success"):
            raise RuntimeError(
                result.get("error")
                or "Jira returned success=false while creating the issue."
            )
        created_issue_key = result.get("issue_key")
        if not created_issue_key:
            raise RuntimeError(
                "Jira create_incident returned no issue_key."
            )

        logger.info(
            "Jira issue created for incident %s: %s",
            incident_id,
            created_issue_key,                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         
        )
        return {
            "jira_status": "CREATED",
            "jira_issue_key": created_issue_key,
            "jira_url": result.get("issue_url"),
            "jira_ticket": created_issue_key,
            "jira_error": None,
        }
    except Exception as exc:
        error = _safe_error(exc)
        logger.error("Jira integration failed for %s: %s", incident_id, error)
        return {
            "jira_status": "FAILED",
            "jira_issue_key": issue_key,
            "jira_url": state.get("jira_url"),
            "jira_ticket": issue_key or state.get("jira_ticket", ""),
            "jira_error": error,
        }

    