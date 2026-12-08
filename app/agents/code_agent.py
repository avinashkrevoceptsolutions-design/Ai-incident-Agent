import json
import re

from app.graphs.IncidentState import IncidentState
from app.services.llm import llm
from app.services.mcp_client import get_github_tools


def decode_mcp_result(result):
    if not isinstance(result, list) or not result:
        return result

    first_item = result[0]
    if not isinstance(first_item, dict) or "text" not in first_item:
        return result

    try:
        return json.loads(first_item["text"])
    except (TypeError, json.JSONDecodeError):
        return result


def require_result_list(result, result_name):
    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(
            f"GitHub {result_name} failed: {result['error']}"
        )

    if not isinstance(result, list):
        raise RuntimeError(
            f"GitHub {result_name} returned an invalid response."
        )

    return result


def extract_source_references(text):
    """Extract Python file/module references and optional function locations."""

    references = []
    seen = set()
    path_pattern = re.compile(
        r"(?<![\w.-])(?:[A-Za-z_][\w.-]*/)+[A-Za-z_][\w.-]*\.py"
    )
    locator_pattern = re.compile(
        r"(?<![\w.])"
        r"(?P<module>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)"
        r"(?::(?P<function>[A-Za-z_]\w*))?"
        r"(?::(?P<line>\d+))?"
        r"(?![\w.])"
    )

    for match in path_pattern.finditer(text or ""):
        file_path = match.group(0).replace("\\", "/")
        key = (file_path, None, None)
        if key not in seen:
            references.append({
                "reference": file_path,
                "file_path": file_path,
                "function": None,
                "line": None,
            })
            seen.add(key)

    for match in locator_pattern.finditer(text or ""):
        module = match.group("module")
        if module.endswith(".py"):
            continue
        function = match.group("function")
        line = match.group("line")
        file_path = f"{module.replace('.', '/')}.py"
        key = (file_path, function, line)
        if key not in seen:
            references.append({
                "reference": match.group(0),
                "file_path": file_path,
                "function": function,
                "line": int(line) if line else None,
            })
            seen.add(key)

    return references


def build_search_terms(state, references):
    terms = []
    for reference in references:
        if reference["function"]:
            terms.append(reference["function"])
        module_name = reference["file_path"].removesuffix(".py")
        terms.append(module_name.rsplit("/", 1)[-1])

    incident_text = " ".join(
        (
            state.get("service", ""),
            state.get("title", ""),
            state.get("description", ""),
            state.get("log_analysis", ""),
        )
    )
    for term in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b", incident_text):
        if "_" in term or term[:1].isupper():
            terms.append(term)

    unique_terms = list(dict.fromkeys(terms))
    if not unique_terms:
        fallback = " ".join(
            (state.get("service", ""), state.get("title", ""))
        ).strip()
        if fallback:
            unique_terms.append(fallback)

    return unique_terms[:8]


def successful_file_result(file_path, result):
    if isinstance(result, dict) and isinstance(result.get("content"), str):
        return {"path": file_path, "content": result["content"]}
    return None                                                                                               

async def code_agent(state: IncidentState):

    tools = await get_github_tools()

    tool_map = {
        tool.name: tool
        for tool in tools
    }

    search_code = tool_map["search_code"]
    get_file = tool_map["get_file"]
    get_recent_commits = tool_map[
        "get_recent_commits"
    ]
    get_commit_diff = tool_map[
        "get_commit_diff"
    ]

    incident_text = "\n".join(
        (state.get("logs", ""), state.get("log_analysis", ""))
    )
    source_references = extract_source_references(incident_text)
    direct_file_contents = []
    direct_file_errors = []
    requested_file_paths = set()

    for reference in source_references:
        file_path = reference["file_path"]
        if file_path in requested_file_paths:
            continue
        requested_file_paths.add(file_path)
        try:
            file_data = decode_mcp_result(
                await get_file.ainvoke({"file_path": file_path})
            )
            file_result = successful_file_result(file_path, file_data)
            if file_result:
                direct_file_contents.append(file_result)
            else:
                direct_file_errors.append(
                    f"{file_path}: GitHub returned no readable file content."
                )
        except Exception as exc:
            direct_file_errors.append(
                f"{file_path}: file could not be retrieved from GitHub ({exc})."
            )

    search_results = []
    search_errors = []
    for search_term in build_search_terms(state, source_references):
        try:
            result = decode_mcp_result(
                await search_code.ainvoke({"query": search_term})
            )
            search_results.extend(
                require_result_list(result, f"code search for '{search_term}'")
            )
        except Exception as exc:
            search_errors.append(
                f"{search_term}: code search failed ({exc})."
            )

    unique_search_results = []
    seen_paths = set()
    for result in search_results:
        if not isinstance(result, dict):
            continue
        file_path = result.get("path")
        if file_path and file_path not in seen_paths:
            unique_search_results.append(result)
            seen_paths.add(file_path)



    commits = await get_recent_commits.ainvoke(
        {
            "limit": 10
        }
    )
    commits = decode_mcp_result(commits)
    commits = require_result_list(
        commits,
        "commit retrieval",
    )



    commit_diffs = []
    changed_file_paths = []
    changed_file_errors = []

    for commit in commits[:5]:
        sha = commit.get("sha") if isinstance(commit, dict) else None
        if not sha:
            continue

        try:
            diff_result = decode_mcp_result(
                await get_commit_diff.ainvoke({"sha": sha})
            )
            if not isinstance(diff_result, dict):
                raise RuntimeError("GitHub returned an invalid commit diff.")
            if diff_result.get("error"):
                raise RuntimeError(diff_result["error"])

            commit_diffs.append(diff_result)
            for changed_file in diff_result.get("changed_files", []):
                if not isinstance(changed_file, dict):
                    continue
                file_path = changed_file.get("filename")
                if file_path and file_path not in changed_file_paths:
                    changed_file_paths.append(file_path)
        except Exception as exc:
            changed_file_errors.append(
                f"{sha}: commit diff retrieval failed ({exc})."
            )



    file_contents = list(direct_file_contents)
    analyzed_paths = {item["path"] for item in direct_file_contents}

    for result in unique_search_results[:5]:

        file_path = result.get("path")

        if not file_path or file_path in analyzed_paths:
            continue

        try:

            file_data = await get_file.ainvoke(
                {
                    "file_path": file_path
                }
            )

            decoded_file_data = decode_mcp_result(file_data)
            file_result = successful_file_result(file_path, decoded_file_data)
            if file_result:
                file_contents.append(file_result)
                analyzed_paths.add(file_path)
            else:
                search_errors.append(
                    f"{file_path}: GitHub returned no readable file content."
                )

        except Exception as exc:

            search_errors.append(
                f"{file_path}: file could not be retrieved from GitHub ({exc})."
            )

    for file_path in changed_file_paths[:10]:
        if file_path in analyzed_paths:
            continue

        try:
            file_data = await get_file.ainvoke({"file_path": file_path})
            decoded_file_data = decode_mcp_result(file_data)
            file_result = successful_file_result(file_path, decoded_file_data)
            if file_result:
                file_contents.append(file_result)
                analyzed_paths.add(file_path)
            else:
                changed_file_errors.append(
                    f"{file_path}: GitHub returned no readable file content."
                )
        except Exception as exc:
            changed_file_errors.append(
                f"{file_path}: file could not be retrieved from GitHub ({exc})."
            )



    code_context = f"""
Direct GitHub Evidence (files successfully retrieved):

{file_contents}


Log-Derived File/Function References:

{source_references}


GitHub Code Search Results:

{unique_search_results}


Missing or Failed Evidence:

{direct_file_errors + search_errors + changed_file_errors}


Recent Commits:

{commits}


Recent Commit Diffs:

{commit_diffs}


Changed Files From Recent Commits:

{changed_file_paths}
"""

    prompt = f"""
You are a Software Engineering Code Investigation Agent.

Investigate the incident using the source-code
evidence retrieved from GitHub.

Incident:
{state["title"]}

Description:
{state["description"]}

Service:
{state["service"]}

Environment:
{state["environment"]}

Log Analysis:
{state["log_analysis"]}

Company Knowledge Analysis:
{state["knowledge_analysis"]}

GitHub Code Context:
{code_context}

Return no more than 5 concise bullets and 100 words total:
- Finding: the specific relevant file/function and code behavior.
- Evidence: the decisive source or commit-diff detail.
- Cause: a source-level cause only when directly supported; otherwise say
    "Not established".
- Fix: the smallest targeted change that addresses the supported cause.
- Missing evidence: include only what is needed to confirm the cause or fix.

Rules:

        - Treat only entries under Direct GitHub Evidence as analyzed source files.
        - Use Recent Commit Diffs to connect incident timing to concrete changes.
        - Use Changed Files From Recent Commits as a file inventory, not source evidence
            unless the file contents appear under Direct GitHub Evidence.
- Treat Log-Derived References as pointers, not proof that a file exists.
- Clearly distinguish direct evidence, log-derived references, assumptions, and missing evidence.
- Use only the supplied GitHub evidence for source-code claims.
- Do not invent files, source code, functions, or implementation details.
- Do not claim a file was analyzed unless its contents appear in Direct GitHub Evidence.
- Do not modify any source code.
- Do not propose that a change was already made.
- Do not repeat the incident description, provide generic advice, or present
    assumptions as findings. If the supplied source does not identify a cause,
    say so and name the single most useful missing evidence.
"""

    response = await llm.ainvoke(prompt)

    return {
        "code_context": code_context,
        "code_analysis": response.content,
        "status": "code_analyzed",
    }