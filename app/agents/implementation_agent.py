import json
from langchain_core.messages import HumanMessage
from typing import Any
from app.states.feature_state import FeatureState


class ImplementationAgent:
    def __init__(self, llm: Any):
        self.llm = llm

    async def implement_feature(self, state: FeatureState) -> FeatureState:
        feature_request = state["feature_request"]
        service = state.get("service", "")
        implementation_plan = state.get("implementation_plan", "{}")
        project_analysis = state.get("project_analysis", "{}")

        prompt = f"""
You are a Senior Software Engineer responsible for implementing a new feature based on an implementation plan.

FEATURE REQUEST:
{feature_request}

TARGET SERVICE:
{service}

PROJECT ANALYSIS:
{project_analysis}

IMPLEMENTATION PLAN:
{implementation_plan}

Your task is to write the actual code changes required to implement this feature based on the plan.
Keep changes within the target service except where the plan requires a cross-service change.

IMPORTANT:
- Return ONLY valid JSON in this exact structure:
    {{
        "implementation_summary": "Summary of changes made",
        "code_changes": {{
            "path/to/file.py": "complete new file content",
            "path/to/another_file.py": "complete new file content"
        }}
    }}
- Make sure to provide complete file content for each file in code_changes, even if only part of it changed.
- Do not include Markdown fences or any text outside the JSON object.
"""

        response = await self.llm.ainvoke([HumanMessage(content=prompt)])
        content = response.content
        if isinstance(content, list):
            content = "".join(str(item) for item in content)
            
        cleaned_content = content.strip()
        if cleaned_content.startswith("```"):
            cleaned_content = cleaned_content.strip("`")
            if cleaned_content.startswith("json"):
                cleaned_content = cleaned_content[4:].lstrip()

        try:
            result = json.loads(cleaned_content)
        except json.JSONDecodeError:
            start = cleaned_content.find("{")
            end = cleaned_content.rfind("}")
            if start != -1 and end != -1:
                result = json.loads(cleaned_content[start:end + 1])
            else:
                raise ValueError("Implementation Agent returned invalid JSON.")

        print("\nImplementation Code Changes Generated")

        return {
            **state,
            "implementation_summary": result.get("implementation_summary", ""),
            "code_changes": result.get("code_changes", {}),    
            "status": "IMPLEMENTED"
        }
