import uuid

from langgraph.types import interrupt
from app.services.llm import llm

from app.agents.project_analyzer_agent import (
    ProjectAnalyzerAgent,
)
from app.states.feature_state import FeatureState
from app.agents.feature_planner_agent import FeaturePlannerAgent
from app.agents.implementation_agent import ImplementationAgent


from app.services.mcp_client import (
    decode_mcp_tool_result,
    get_github_tools,
    require_mcp_dict,
)


def create_project_analyzer_node():
    """
    Creates the LangGraph node responsible for
    understanding the GitHub project.
    """       
    async def project_analyzer_node( state: FeatureState,) -> FeatureState:

        github_tools = await get_github_tools()
        analyzer = ProjectAnalyzerAgent(
            github_tools=github_tools,
            llm=llm,
        )
        return await analyzer.analyze(
            state
        )

    return project_analyzer_node

def create_feature_planner_node():
    """
    Creates the LangGraph node responsible for
    planning the feature implementation.
    """

    planner = FeaturePlannerAgent(
        llm=llm,
    )

    async def feature_planner_node( state: FeatureState,) -> FeatureState:

        return await planner.create_plan(
            state
        )

    return feature_planner_node

def create_implementation_node():
    """
    Creates the LangGraph node responsible for
    implementing the feature code.
    """

    implementer = ImplementationAgent(
        llm=llm,
    )

    async def implementation_node( state: FeatureState,) -> FeatureState:

        return await implementer.implement_feature(
            state
        )

    return implementation_node

def create_feature_branch_node():
    async def create_feature_branch_node(state: FeatureState) -> FeatureState:
        tools = await get_github_tools()
        tool_map = {tool.name: tool for tool in tools}
        create_branch = tool_map.get("create_branch")

        if create_branch is None:
            raise RuntimeError("GitHub MCP create_branch tool is unavailable.")

        branch_name = (
            f"ai-feature/{state['feature_id']}-"
            f"{uuid.uuid4().hex[:8]}"
        )
        result = require_mcp_dict(
            await create_branch.ainvoke({"branch_name": branch_name}),
            "create_branch",
        )

        if not result.get("success"):
            raise RuntimeError(
                "Failed to create feature branch: "
                f"{result.get('error', 'GitHub returned success=false.')}"
            )

        return {
            **state,
            "branch_name": branch_name,
            "status": "BRANCH_CREATED",
        }

    return create_feature_branch_node


def create_human_review_node():
    def human_review_node(state: FeatureState) -> FeatureState:
        decision = interrupt({
            "type": "feature_approval",
            "feature_id": state.get("feature_id"),
            "plan": state.get("implementation_plan"),
            "message": "Approve or reject feature implementation plan."
        })
        
        return {
            **state,
            "approval_status": "APPROVED" if decision == "approve" else "REJECTED",
            "status": "REVIEWED"
        }
    return human_review_node


def create_testing_node():
    async def testing_node(state: FeatureState) -> FeatureState:
        tools = await get_github_tools()
        tool_map = {tool.name: tool for tool in tools}
        run_tests = tool_map.get("run_tests")
        if run_tests is None:
            raise RuntimeError("GitHub MCP run_tests tool is unavailable.")

        result = decode_mcp_tool_result(
            await run_tests.ainvoke(
                {
                    "branch": state["branch_name"],
                    "incident_id": state["feature_id"],
                }
            )
        )
        if not isinstance(result, dict) or not result.get("success"):
            return {
                **state,
                "test_status": "TRIGGER_FAILED",
                "test_summary": str(result),
                "status": "TEST_TRIGGER_FAILED",
            }

        return {
            **state,
            "test_status": "RUNNING",
            "test_summary": "GitHub Actions tests have been triggered.",
            "test_attempt": state.get("test_attempt", 0) + 1,
            "status": "TESTS_RUNNING",
        }
    return testing_node


async def handle_feature_test_failure( state: FeatureState, test_run_id: str,) -> FeatureState:
    tools = await get_github_tools()
    tool_map = {tool.name: tool for tool in tools}
    get_test_logs = tool_map.get("get_test_logs")
    if get_test_logs is None:                        
        raise RuntimeError("GitHub MCP get_test_logs tool is unavailable.")

    logs_result = decode_mcp_tool_result(
        await get_test_logs.ainvoke({"run_id": int(test_run_id)})
    )
    if isinstance(logs_result, dict) and logs_result.get("error"):
        raise RuntimeError(logs_result["error"])
    logs = (
        logs_result.get("logs", "")
        if isinstance(logs_result, dict)
        else str(logs_result)
    )

    response = await llm.ainvoke(f"""
You are analyzing a failed feature test run. Use only the supplied test logs.


Feature request:
{state.get("feature_request", "")}

Implementation summary:
{state.get("implementation_summary", "")}

Test attempt: {state.get("test_attempt", 0)}

Test logs:
{logs}

Briefly identify the failure and likely cause. Do not claim the code was
changed or that the tests passed.
""")
    analysis = response.content
    if isinstance(analysis, list):
        analysis = "".join(str(item) for item in analysis)

    updated_state = {
        **state,
        "test_logs": logs,
        "test_failures": str(analysis),
    }
    attempt = state.get("test_attempt", 0)
    max_attempts = state.get("max_test_attempts", 3)
    if attempt >= max_attempts:
        return {
            **updated_state,
            "test_status": "FAILED",
            "test_summary": (
                f"Tests failed after {attempt} attempts. "
                "Failure details are available in test_failures."
            ),
            "status": "TESTS_FAILED",
        }

    run_tests = tool_map.get("run_tests")
    if run_tests is None:
        raise RuntimeError("GitHub MCP run_tests tool is unavailable.")
    retry_result = decode_mcp_tool_result(
        await run_tests.ainvoke(
            {
                "branch": state["branch_name"],
                "incident_id": state["feature_id"],
            }
        )
    )
    if not isinstance(retry_result, dict) or not retry_result.get("success"):           
        return {                                                              
            **updated_state,
            "test_status": "TRIGGER_FAILED",
            "test_summary": str(retry_result),
            "status": "TEST_TRIGGER_FAILED",
        }

    return {
        **updated_state,
        "test_status": "RUNNING",
        "test_run_id": "",
        "test_summary": (
            f"Test attempt {attempt} failed; failure analyzed. "
            f"Retrying test attempt {attempt + 1} of {max_attempts}."
        ),
        "test_attempt": attempt + 1,
        "status": "TESTS_RETRYING",
    }

def create_pr_node():
    async def pr_node(state: FeatureState) -> FeatureState:
        tools = await get_github_tools()
        tool_map = {tool.name: tool for tool in tools}
        required_tools = {"update_file", "create_pull_request"}
        missing_tools = required_tools - tool_map.keys()

        if missing_tools:
            raise RuntimeError(
                "GitHub MCP write tools are unavailable: "
                f"{', '.join(sorted(missing_tools))}."
            )

        branch_name = state.get("branch_name")
        code_changes = state.get("code_changes", {})

        if not branch_name:
            raise RuntimeError("Feature branch was not created.")
        if not code_changes:
            raise RuntimeError("No feature code changes were generated.")

        commit_sha = ""
        for file_path, content in code_changes.items():
            update_result = require_mcp_dict(
                await tool_map["update_file"].ainvoke(
                    {
                        "file_path": file_path,
                        "content": content,
                        "commit_message": (
                            f"Implement feature {state['feature_id']}"
                        ),
                        "branch": branch_name,
                    }
                ),
                "update_file",
            )
            if not update_result.get("success"):
                raise RuntimeError(
                    f"Failed to commit {file_path}: "
                    f"{update_result.get('error', 'GitHub returned success=false.')}"
                )
            commit_sha = update_result.get("commit_sha", commit_sha)

        pull_request_result = require_mcp_dict(
            await tool_map["create_pull_request"].ainvoke(
                {
                    "title": (
                        f"Feature: {state.get('service', 'service')} - "
                        f"{state.get('feature_request', state['feature_id'])}"
                    ),
                    "body": (
                        f"## Feature\n\n{state.get('feature_request', '')}\n\n"
                        f"## Target service\n\n{state.get('service', '')}\n\n"
                        f"## Implementation summary\n\n"
                        f"{state.get('implementation_summary', '')}\n\n"
                        f"## Plan\n\n{state.get('implementation_plan', '')}\n\n"
                        "## Approval\n\n"
                        "This feature implementation was approved through "
                        "the feature workflow."
                    ),
                    "head_branch": branch_name,
                }
            ),
            "create_pull_request",
        )

        if not pull_request_result.get("success"):
            raise RuntimeError(
                "Failed to create feature pull request: "
                f"{pull_request_result.get('error', 'GitHub returned success=false.')}"
            )

        return {
            **state,
            "commit_id": commit_sha,
            "pull_request_number": pull_request_result.get("number"),
            "pull_request_url": pull_request_result.get("url", ""),
            "status": "PR_CREATED"                                                                       
        }

    return pr_node


