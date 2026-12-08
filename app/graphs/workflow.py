
from langgraph.graph import (StateGraph,START,END,)

from langgraph.checkpoint.memory import MemorySaver

from app.graphs.IncidentState import IncidentState

from app.agents.log_agent import log_agent
from app.agents.rag_agent import rag_agent
from app.agents.code_agent import code_agent
from app.agents.root_cause_agent import root_cause_agent
from app.agents.fix_agent import fix_agent
from app.agents.approval_agent import approval_agent
from app.agents.github_fix_agent import github_fix_agent
from app.agents.testing_agent import testing_agent
from app.agents.test_result_agent import test_result_agent
from app.agents.test_failure_agent import test_failure_agent
from app.services.qdrant_service import index_incident
from app.agents.jira_agent import jira_agent
from app.agents.report_agent import report_agent


def route_after_approval( state: IncidentState,):
    """
    Decide what should happen after human approval.
    """

    if state["approval_status"] == "APPROVED":
        return "github_fix_agent"

    return "jira_agent"


def route_after_fix( state: IncidentState,):
    """Only send fixes with concrete file changes for approval."""

    if state.get("code_changes"):
        return "approval_agent"

    return "jira_agent"


def route_test_result( state: IncidentState,):
    """
    Decide what should happen after test results.
    """

    test_status = state["test_status"]

    if test_status == "PASSED":
        return "passed"

    
    if test_status == "FAILED":

        if (state["test_attempt"] >= state["max_test_attempts"]):
            return "human_review"

        return "failed"

    return "running"


def route_after_jira(state: IncidentState):
    """Preserve the existing final report for successfully tested fixes."""

    if state.get("test_status") == "PASSED":
        return "report_agent"
    return END


def build_incident_workflow():

    workflow = StateGraph(IncidentState)

    workflow.add_node(
        "log_agent",
        log_agent,
    )

    workflow.add_node(
        "rag_agent",
        rag_agent,
    )

    workflow.add_node(
        "code_agent",
        code_agent,
    )

    workflow.add_node(
        "root_cause_agent",
        root_cause_agent,           
    )

    workflow.add_node(
        "fix_agent",
        fix_agent,
    )

    workflow.add_node(
        "approval_agent",
        approval_agent,
    )               

    workflow.add_node(
        "github_fix_agent",
        github_fix_agent,
    )          
                                           
    workflow.add_node(
        "testing_agent",
        testing_agent,
    )

    workflow.add_node(
        "test_result_agent",
        test_result_agent,
    )

    workflow.add_node(
        "test_failure_agent",
        test_failure_agent,
    )
    workflow.add_node("jira_create_agent", jira_agent)
    workflow.add_node("jira_agent", jira_agent)
    workflow.add_node("report_agent", report_agent)

    workflow.add_edge(
        START,
        "jira_create_agent",
    )
    workflow.add_edge(
        "jira_create_agent",
        "log_agent",
    )

    workflow.add_edge(
        "log_agent",
        "rag_agent",
    )

    workflow.add_edge(
        "rag_agent",
        "code_agent",
    )

    workflow.add_edge(
        "code_agent",
        "root_cause_agent",
    )

    workflow.add_edge(
        "root_cause_agent",
        "fix_agent",
    )

    workflow.add_conditional_edges(
        "fix_agent",
        route_after_fix,
        {
            "approval_agent": "approval_agent",
            "jira_agent": "jira_agent",
        },
    )

    workflow.add_conditional_edges(
        "approval_agent",
        route_after_approval,
        {
            "github_fix_agent": "github_fix_agent",
            "jira_agent": "jira_agent",
        },
    )

    workflow.add_edge(
        "github_fix_agent",
        "testing_agent",
    )
   
    workflow.add_edge(
        "testing_agent",
        "test_result_agent",
    )

    workflow.add_conditional_edges(
        "test_result_agent",
        route_test_result,
        {
           
            "passed": "jira_agent",

            "failed": "test_failure_agent",

            "running": "jira_agent",

            "human_review": "jira_agent",
        },
    )


    workflow.add_edge(
        "test_failure_agent",
        "testing_agent",
    )

    workflow.add_conditional_edges(
        "jira_agent",
        route_after_jira,
        {
            "report_agent": "report_agent",
            END: END,
        },
    )

    workflow.add_edge(
    "report_agent",
    END
    )

    checkpointer = MemorySaver()

    compiled_graph = workflow.compile(
        checkpointer=checkpointer,
    )
    return compiled_graph


graph = build_incident_workflow()



async def run_incident_workflow(
    incident_id: str,
    title: str,
    description: str,
    severity: str,
    service: str,
    environment: str,
):
    """
    Start the complete incident workflow.
    """


    initial_state: IncidentState = {

    
        "incident_id": incident_id,

        "title": title,

        "description": description,

        "severity": severity,

        "service": service,

        "environment": environment,

       
        "logs": "",

        "log_analysis": "",

        "knowledge": "",

        "knowledge_analysis": "",

        "code_context": "",

        "code_analysis": "",

        "root_cause": "",

        "root_cause_confidence": "",

        "root_cause_evidence": "",

        "proposed_fix": "",

        "files_to_modify": "",

        "fix_reason": "",

        "fix_risk": "",

        "testing_plan": "",

        "approval_status": "PENDING",

        "approval_feedback": "",

 
        "code_changes": [],

        "github_branch": "",

        "github_commit_sha": "",

        "github_pr_number": 0,

        "github_pr_url": "",

        "test_status": "",
        "test_run_id": "",
        "test_summary": "",
        "test_logs": "",
        "test_failures": "",
        "test_attempt": 0,
        "max_test_attempts": 3,
        "status": "investigating",
        "jira_ticket": "",
        "jira_status": "PENDING",
        "jira_issue_key": None,
        "jira_url": None,
        "jira_error": None,
    }

    config = {
        "configurable": {
            "thread_id": incident_id,
        }
    }



    result = await graph.ainvoke(
        initial_state,
        config=config,
    )

    index_incident(result)

    return result
