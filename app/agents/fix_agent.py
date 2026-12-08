import json

from app.services.llm import llm
from app.graphs.IncidentState import IncidentState


def parse_fix_response(content: str) -> dict:

    cleaned_content = content.strip()

    if cleaned_content.startswith("```"):
        cleaned_content = cleaned_content.strip("`")
        if cleaned_content.startswith("json"):
            cleaned_content = cleaned_content[4:].lstrip()

    try:
        result = json.loads(cleaned_content)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Fix agent returned invalid JSON."
        ) from exc

    if not isinstance(result, dict):
        raise ValueError("Fix agent response must be a JSON object.")

    code_changes = result.get("code_changes", [])
    result["code_changes"] = code_changes

    if not isinstance(code_changes, list):
        raise ValueError(
            "Fix agent response code_changes must be a JSON array."
        )

    for change in code_changes:
        if not isinstance(change, dict):
            raise ValueError("Each code change must be a JSON object.")
        if not change.get("file_path") or not change.get("new_content"):
            raise ValueError(
                "Each code change needs file_path and new_content."
            )

    return result


async def fix_agent( state: IncidentState):

    investigation = f"""

{state["root_cause"]}

{state["root_cause_evidence"]}

{state["code_analysis"]}

{state["code_context"]}

{state["knowledge_analysis"]}
"""
    prompt = f"""
You are a Senior Software Engineer
responsible for proposing a safe fix for
a production incident.

Incident:

Title:
{state["title"]}

Description:
{state["description"]}

Severity:
{state["severity"]}

Service:
{state["service"]}

Environment:
{state["environment"]}


Investigation:

{investigation}

Your task is to propose a code-level solution
for the identified root cause.

Provide:

1. Proposed fix
2. Files that should be modified
3. Specific code areas that should be changed
4. Why the fix solves the root cause
5. Potential risks
6. Testing strategy
7. Rollback considerations


IMPORTANT SAFETY RULES:

- Do NOT modify GitHub.
- Do NOT create a branch.
- Do NOT create a pull request.
- Do NOT claim that the fix has been implemented.
- Do NOT invent files.
- Do NOT invent source code.
- Do NOT propose unrelated refactoring.
- Only propose changes supported by the evidence.
- Minimize the number of files changed.
- Preserve existing application behavior wherever possible.
- The proposed fix must be reviewed by a human engineer
  before implementation.

Clearly separate:
- Return JSON only, with this exact structure:
    {{
        "proposed_fix": "...",
        "files_to_modify": "...",
        "fix_reason": "...",
        "fix_risk": "...",
        "testing_plan": "...",
        "code_changes": [
            {{"file_path": "path/to/file", "new_content": "complete file content"}}
        ]
    }}
- Include complete replacement content in every code_changes item.
- If the evidence does not support a safe code change, set code_changes to
  an empty array and explain that limitation in proposed_fix and fix_reason.
- Do not include Markdown fences or any text outside the JSON object.
"""
    response = await llm.ainvoke(prompt)

    fix_result = parse_fix_response(response.content)

    return {
        "proposed_fix": fix_result["proposed_fix"],

        "files_to_modify": fix_result["files_to_modify"],

        "fix_reason": fix_result["fix_reason"],

        "fix_risk": fix_result["fix_risk"],

        "testing_plan": fix_result["testing_plan"],

        "code_changes": fix_result["code_changes"],

        "status": (
            "fix_proposed"
            if fix_result["code_changes"]
            else "fix_not_available"
        ),
    }