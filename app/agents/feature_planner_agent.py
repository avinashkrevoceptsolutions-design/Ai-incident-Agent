
import json
import os

from langchain_core.messages import HumanMessage
from typing import Any

from app.states.feature_state import FeatureState


class FeaturePlannerAgent:

    def __init__(self, llm: Any):
        self.llm = llm

    async def create_plan(self, state: FeatureState) -> FeatureState:

        feature_request = state["feature_request"]
        service = state.get("service", "")
        project_analysis = state.get("project_analysis", "{}")
        project_structure = state.get("project_structure", [])

        prompt = f"""
You are a senior software engineer and technical architect.
You need to create an implementation plan for a new feature
in an existing software project.

FEATURE REQUEST:
{feature_request}                                                                 

TARGET SERVICE:
{service}

PROJECT ANALYSIS:                                                                  
{project_analysis}

PROJECT STRUCTURE:
{json.dumps(project_structure, indent=2)}

Create a concise implementation plan containing only information needed
to implement and review the feature.
The plan must consider the existing project architecture
and coding patterns.            
Keep the proposed changes focused on the target service unless a necessary
cross-service change is supported by the project analysis.

IMPORTANT:

Do not invent files unnecessarily.

Only suggest files that make sense based on the                               
Use 3-5 short, concrete implementation steps.
List only files and change categories that are actually relevant.
Omit empty sections, generic advice, explanations, and risks or rollback
details unless they are specific and important to this feature.
Keep each item to one concise sentence or path.

    ],
    "files_to_create": [
        "path/to/file.py"
    ],
    "files_to_modify": [
        "path/to/existing_file.py"
    ],
    "test_changes": [
        "Description"
    ]
}}

Include other change categories (backend_changes, api_changes,
database_changes, frontend_changes, authentication_changes, dependencies,
risks, rollback_plan) only when they contain feature-specific information.
"""

        response = await self.llm.ainvoke(
            [HumanMessage(content=prompt)]
        )

        content = response.content

        if isinstance(content, list):
            content = "".join(str(item) for item in content)

        try:
            plan = json.loads(content)

        except json.JSONDecodeError:

            start = content.find("{")
            end = content.rfind("}")

            if start != -1 and end != -1:
                plan = json.loads(
                    content[start:end + 1]
                )
            else:
                raise ValueError(
                    "Feature Planner returned invalid JSON."
                )

        return {
            **state,

            "implementation_plan": json.dumps(
                plan,
                indent=2
            ),    

            "files_to_create": plan.get(
                "files_to_create",
                []
            ),

            "files_to_modify": plan.get(
                "files_to_modify",
                []
            ),

            "database_changes": plan.get(
                "database_changes",
                []
            ),

            "api_changes": plan.get(
                "api_changes",
                []
            ),

            "frontend_changes": plan.get(
                "frontend_changes",
                []
            ),

            "test_changes": plan.get(
                "test_changes",
                []
            ),

            "status": "AWAITING_APPROVAL"
        }

