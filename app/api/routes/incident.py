
import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from langgraph.types import Command

from app.graphs.workflow import ( graph, run_incident_workflow,)
from app.services.qdrant_service import (
    get_incident_analyses,
    get_incident_record,
    index_incident,
)
from app.services.mcp_client import decode_mcp_tool_result, get_github_tools


router = APIRouter(
    prefix="/incidents",
    tags=["Incidents"],
)

class IncidentRequest(BaseModel):
    title: str
    description: str
    severity: str = "medium"
    service: str = "unknown"
    environment: str = "production"

class ApprovalRequest(BaseModel):
    decision: str

class IncidentResponse(BaseModel):
    incident_id: str
    status: str
    log_analysis: str
    knowledge_analysis: str
    code_analysis: str


class IncidentDetailsResponse(BaseModel):
    incident_id: str
    status: str
    root_cause_confidence: str
    proposed_fix: str
    files_to_modify: str
    fix_reason: str
    fix_risk: str


class IncidentAnalysisResponse(BaseModel):
    incident_id: str
    log_analysis: str
    knowledge_analysis: str
    code_analysis: str


class TestingResponse(BaseModel):
    incident_id: str
    status: str | None = None
    test_status: str | None = None
    testing_plan: str | None = None
    test_summary: str | None = None
    test_run_id: str | None = None
    test_attempt: int | None = None
    branch: str | None = None


class FixIncidentResponse(BaseModel):
    incident_id: str
    status: str
    proposed_fix: str
    files_to_modify: str
    fix_reason: str
    fix_risk: str




@router.post( "/",response_model=IncidentResponse,)
async def create_incident(
    request: IncidentRequest,
):

    incident_id = (
        f"INC-{uuid.uuid4().hex[:8].upper()}"
    )
    result = await run_incident_workflow(
        incident_id=incident_id,
        title=request.title,
        description=request.description,
        severity=request.severity,
        service=request.service,
        environment=request.environment,
    )

    return IncidentResponse(
        incident_id=result["incident_id"],
        status=result["status"],
        log_analysis=result["log_analysis"],
        knowledge_analysis=result["knowledge_analysis"],
        code_analysis=result["code_analysis"],
    )


@router.get("/{incident_id}", response_model=IncidentDetailsResponse)
async def get_incident(incident_id: str):
    state = get_incident_record(incident_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Incident '{incident_id}' was not found.",
        )

    return IncidentDetailsResponse(
        incident_id=state.get("incident_id", incident_id),
        status=state.get("status", "unknown"),
        root_cause_confidence=state.get("root_cause_confidence", ""),
        proposed_fix=state.get("proposed_fix", ""),
        files_to_modify=state.get("files_to_modify", ""),
        fix_reason=state.get("fix_reason", ""),
        fix_risk=state.get("fix_risk", ""),
    )


@router.get("/{incident_id}/analysis", response_model=IncidentAnalysisResponse)
async def get_incident_analysis(incident_id: str):
    analyses = get_incident_analyses(incident_id)
    if analyses is None:
        raise HTTPException(
            status_code=404,
            detail=f"Saved analyses for incident '{incident_id}' were not found.",
        )

    return IncidentAnalysisResponse(
        incident_id=incident_id,
        log_analysis=analyses["log_analysis"],
        knowledge_analysis=analyses["knowledge_analysis"],
        code_analysis=analyses["code_analysis"],
    )


@router.get("/{incident_id}/testing", response_model=TestingResponse, response_model_exclude_none=True,)
async def get_testing_details(incident_id: str):
    state = get_incident_record(incident_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Incident '{incident_id}' was not found.",
        )
    test_status = state.get("test_status")
    test_summary = state.get("test_summary")
    test_run_id = state.get("test_run_id")
    branch = state.get("github_branch")

    if test_status in {"RUNNING", "WAITING"} and branch:
        tools = await get_github_tools()
        tool_map = {tool.name: tool for tool in tools}
        result = decode_mcp_tool_result(
            await tool_map["get_test_run"].ainvoke(
                {
                    "branch": branch,
                    "incident_id": incident_id,
                }
            )
        )

        if not result.get("found"):
            test_status = "WAITING"
            test_summary = "Waiting for the GitHub Actions run to appear."
        else:
            test_run_id = str(result["run_id"])
            if result["status"] != "completed":
                test_status = "RUNNING"
                test_summary = "GitHub Actions tests are still running."
            elif result.get("conclusion") == "success":
                test_status = "PASSED"
                test_summary = "All tests passed."
            else:
                test_status = "FAILED"
                test_summary = "Automated tests failed."

    return TestingResponse(
        incident_id=state.get("incident_id", incident_id),
        status=state.get("status") or None,
        test_status=test_status or None,
        testing_plan=state.get("testing_plan") or None,
        test_summary=test_summary or None,
        test_run_id=test_run_id or None,
        test_attempt=state.get("test_attempt"),
        branch=branch or None,
    )


@router.get("/{incident_id}/fix", response_model=FixIncidentResponse)
async def get_fix_incident(incident_id: str):
    state = get_incident_record(incident_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Incident '{incident_id}' was not found.",
        )

    return FixIncidentResponse(
        incident_id=state.get("incident_id", incident_id),
        status=state.get("status", "unknown"),
        proposed_fix=state.get("proposed_fix", ""),
        files_to_modify=state.get("files_to_modify", ""),
        fix_reason=state.get("fix_reason", ""),
        fix_risk=state.get("fix_risk", ""),
    )


@router.post("/{incident_id}/approval")
async def approve_incident(incident_id: str, request: ApprovalRequest):

    
    decision = request.decision.lower().strip()

    if decision not in ["approve", "reject"]:
        raise HTTPException(
            status_code=400,
            detail="Decision must be 'approve' or 'reject'",
        )

    config = {
        "configurable": {
            "thread_id": incident_id,
        },
        "recursion_limit": 100,
    }

    result = await graph.ainvoke(
        Command(resume=decision),
        config=config,
    )
    index_incident(result)

    return {**result, "decision": decision}

