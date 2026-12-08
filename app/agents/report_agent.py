from app.graphs.IncidentState import IncidentState
from app.services.llm import llm


async def report_agent(state: IncidentState):

    prompt = f"""
Create a final software incident report.

Incident ID:
{state.get("incident_id")}

Title:
{state.get("title")}

Severity:
{state.get("severity")}

Service:
{state.get("service")}

Log Analysis:
{state.get("log_analysis")}

Knowledge Analysis:
{state.get("knowledge_analysis")}

Code Analysis:
{state.get("code_analysis")}

Root Cause:
{state.get("root_cause")}

Root Cause Confidence:
{state.get("root_cause_confidence")}

Proposed Fix:
{state.get("proposed_fix")}

Approval:
{state.get("approval_status")}

GitHub PR:
{state.get("pr_url")}

Test Status:
{state.get("test_status")}

Jira:
{state.get("jira_ticket")}

Create a concise final report with:

1. Incident Summary
2. Impact
3. Investigation
4. Root Cause
5. Proposed Fix
6. Approval
7. GitHub PR
8. Testing
9. Jira Status
10. Final Resolution
"""
    response = await llm.ainvoke(prompt)

    return {
        "final_report": response.content,
        "incident_status": "RESOLVED"
    }