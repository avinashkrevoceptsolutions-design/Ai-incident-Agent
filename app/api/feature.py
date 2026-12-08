
from fastapi import APIRouter
from fastapi import HTTPException
from langchain_anthropic.chat_models import AnthropicAuthenticationError
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from langgraph.types import Command
import os
import uuid

load_dotenv()

from app.graphs.featureworkflow import feature_graph
from app.graphs.feature_nodes import handle_feature_test_failure
from app.services.mcp_client import decode_mcp_tool_result, get_github_tools
from app.services.qdrant_service import get_feature_record, index_feature


router = APIRouter(
    prefix="/features",
    tags=["Features"],
)


class FeatureRequest(BaseModel):

    feature_description: str = Field(
        ...,
        min_length=5,
        description="Feature that should be implemented",
    )

    service: str = Field(
        ...,
        min_length=1,
        description="Application service to add the feature to",
        examples=["auth service"],
    )


class FeatureTestingResponse(BaseModel):
    feature_id: str
    status: str
    test_status: str | None = None
    test_summary: str | None = None
    test_run_id: str | None = None
    test_attempt: int | None = None
    branch_name: str | None = None
    pull_request_url: str | None = None


class ApprovalRequest(BaseModel):
    decision: str


@router.post("")
async def create_feature( request: FeatureRequest,):

    github_owner = os.getenv("GITHUB_OWNER")
    github_repo = os.getenv("GITHUB_REPO")

    if not github_owner or not github_repo:
        raise HTTPException(
            status_code=500,
            detail="GITHUB_OWNER and GITHUB_REPO are not configured",
        )

    repository = f"{github_owner}/{github_repo}"

    feature_id = (
        f"FEAT-{uuid.uuid4().hex[:8].upper()}"
    )


    initial_state = {
        "feature_id": feature_id,
        "feature_request": request.feature_description,
        "service": request.service,
        "repository": repository,
        "base_branch": "main",
        "status": "RECEIVED",
        "fix_attempts": 0,
        "test_attempt": 0,
        "max_test_attempts": 3,
    }



    config = {
        "configurable": {
            "thread_id": feature_id,
        },
    }

    try:
        result = await feature_graph.ainvoke(
            initial_state,
            config=config,
        )
    except AnthropicAuthenticationError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "Anthropic rejected the configured API key. Set a valid "
                "ANTHROPIC_API_KEY in .env and restart the API."
            ),
        ) from exc

    index_feature(result)

    return {
        "message": "Features created successfully",
        "feature_id": feature_id,
    }


@router.get("/{feature_id}")
async def get_feature(feature_id: str):
    state = get_feature_record(feature_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feature '{feature_id}' was not found.",
        )

    return state


@router.post("/{feature_id}/approval")
async def approve_feature(feature_id: str, request: ApprovalRequest):
    decision = request.decision.lower().strip()

    if decision not in {"approve", "reject"}:
        raise HTTPException(
            status_code=400,
            detail="Decision must be 'approve' or 'reject'",
        )

    config = {
        "configurable": {
            "thread_id": feature_id,
        },
        "recursion_limit": 100,
    }

    result = await feature_graph.ainvoke(
        Command(resume=decision),
        config=config,
    )
    index_feature({**result, "decision": decision})

    return {**result, "decision": decision}


@router.get(
    "/{feature_id}/testing",
    response_model=FeatureTestingResponse,
    response_model_exclude_none=True,
)
async def get_feature_testing(feature_id: str):
    state = get_feature_record(feature_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feature '{feature_id}' was not found.",
        )

    config = {"configurable": {"thread_id": feature_id}}
    test_status = state.get("test_status")
    test_summary = state.get("test_summary")
    test_run_id = state.get("test_run_id")
    test_attempt = state.get("test_attempt", 0)
    branch_name = state.get("branch_name")
    feature_status = state.get("status", "unknown")

    if test_status in {"RUNNING", "WAITING"} and branch_name:
        tools = await get_github_tools()
        tool_map = {tool.name: tool for tool in tools}
        get_test_run = tool_map.get("get_test_run")
        if get_test_run is None:
            raise HTTPException(
                status_code=503,
                detail="GitHub MCP get_test_run tool is unavailable.",
            )

        result = decode_mcp_tool_result(
            await get_test_run.ainvoke(
                {
                    "branch": branch_name,
                    "incident_id": feature_id,
                }
            )
        )

        if not isinstance(result, dict) or result.get("error"):
            test_status = "ERROR"
            test_summary = str(result)
        elif not result.get("found"):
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

        if test_status == "FAILED":
            failure_state = await handle_feature_test_failure(
                {
                    **state,
                    "test_status": test_status,
                    "test_run_id": test_run_id or "",
                    "test_summary": test_summary or "",
                },
                test_run_id or "",
            )
            feature_graph.update_state(config, failure_state)
            test_status = failure_state.get("test_status")
            test_summary = failure_state.get("test_summary")
            test_run_id = failure_state.get("test_run_id") or ""
            test_attempt = failure_state.get("test_attempt", test_attempt)
            feature_status = failure_state.get("status", "TESTS_FAILED")
            state = failure_state
        else:
            feature_status = (
                f"TESTS_{test_status}"
                if test_status in {"PASSED", "ERROR"}
                else state.get("status", "TESTS_RUNNING")
            )
            feature_graph.update_state(
                config,
                {
                    "test_status": test_status,
                    "test_run_id": test_run_id or "",
                    "test_summary": test_summary or "",
                    "status": feature_status,
                },
            )
            state = {
                **state,
                "test_status": test_status,
                "test_run_id": test_run_id or "",
                "test_summary": test_summary or "",
                "status": feature_status,
            }

        index_feature(state)

    return FeatureTestingResponse(
        feature_id=feature_id,
        status=feature_status,
        test_status=test_status,
        test_summary=test_summary,
        test_run_id=test_run_id,
        test_attempt=test_attempt,
        branch_name=branch_name,
        pull_request_url=state.get("pull_request_url"),
    )


