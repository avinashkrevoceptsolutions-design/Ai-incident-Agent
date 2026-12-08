import ast
import json
import re
from typing import Any

from langchain_core.messages import HumanMessage

from app.services.mcp_client import decode_mcp_tool_result
from app.states.feature_state import FeatureState


class ProjectAnalyzerAgent:
    """Analyze a GitHub repository before making feature changes."""

    def __init__(self, github_tools: list[Any], llm: Any):
        self.github_tools = github_tools
        self.llm = llm

    def _get_tool(self, tool_name: str) -> Any:
        for tool in self.github_tools:
            if tool.name == tool_name:
                return tool

        raise ValueError(f"GitHub MCP tool '{tool_name}' was not found.")

    async def _call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        tool = self._get_tool(tool_name)
        result = decode_mcp_tool_result(await tool.ainvoke(arguments))

        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError(
                f"GitHub MCP tool '{tool_name}' failed: {result['error']}"
            )

        return result

    async def analyze(self, state: FeatureState) -> FeatureState:
        feature_request = state["feature_request"]
        service = state.get("service", "")
        base_branch = state.get("base_branch", "main")

        repository_info = await self._call_tool("get_repository", {})
        file_structure = await self._call_tool(
            "list_files",
            {"path": "", "branch": base_branch},
        )
        important_files = self._select_important_files(
            file_structure,
            feature_request=feature_request,
            service=service,
        )

        file_contents = {}
        for file_path in important_files:
            file_contents[file_path] = await self._call_tool(
                "get_file",
                {"file_path": file_path, "branch": base_branch},
            )

        project_analysis = await self._analyze_with_llm(
            repository_info=repository_info,
            file_structure=file_structure,
            file_contents=file_contents,
            feature_request=feature_request,
            service=service,
        )

        return {
            **state,
            "project_structure": self._normalize_file_structure(file_structure),
            "project_analysis": json.dumps(project_analysis, indent=2),
            "technologies": project_analysis.get("technologies", []),
            "architecture": project_analysis.get("architecture", ""),
            "status": "PROJECT_ANALYZED",
        }

    def _select_important_files(self,file_structure: Any,feature_request: str = "",service: str = "",) -> list[str]:
        files = self._normalize_file_structure(file_structure)
        priority_files = {
            "README.md",
            "pyproject.toml",
            "requirements.txt",
            "package.json",
            "package-lock.json",
            "docker-compose.yml",
            "Dockerfile",
            ".env.example",
            "main.py",
            "app/main.py",
            "src/main.py",
        }
        source_extensions = {
            ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go",
            ".cs", ".php", ".rb", ".rs", ".kt", ".swift",
        }
        ignored_directories = {
            ".git", ".venv", "venv", "node_modules", "vendor",
            "dist", "build", "coverage", "__pycache__",
        }
        feature_terms = {
            term.lower()
            for term in re.findall(r"[A-Za-z0-9_]+", f"{service} {feature_request}")
            if len(term) > 2
        }

        def is_source_file(path: str) -> bool:
            parts = path.lower().split("/")
            return (
                parts[-1].endswith(tuple(source_extensions))
                and not ignored_directories.intersection(parts)
            )

        def feature_relevance(path: str) -> int:
            path_terms = set(re.findall(r"[a-z0-9]+", path.lower()))
            return len(feature_terms.intersection(path_terms))

        selected: list[str] = []

        def add(path: str) -> None:
            if path in files and path not in selected:
                selected.append(path)

        for path in files:
            if path in priority_files:
                add(path)

        source_files = [path for path in files if is_source_file(path)]
        source_files.sort(
            key=lambda path: (
                -feature_relevance(path),
                path.count("/"),
                path.lower(),
            )
        )
        for path in source_files:
            add(path)

        for path in files:
            lower_path = path.lower()
            if any(
                keyword in lower_path
                for keyword in ("config", "settings", "router", "routes")
            ):
                add(path)

        return selected[:25]

    async def _analyze_with_llm( self, repository_info: Any, file_structure: Any, file_contents: dict[str, Any], feature_request: str, service: str,) -> dict[str, Any]:

        prompt = f"""
You are a senior software architect and technology auditor.

Analyze the actual GitHub repository to understand its technologies,
architecture, coding patterns, and files relevant to the requested
feature. Use only available repository evidence.

FEATURE REQUEST:
{feature_request}

TARGET SERVICE:
{service}

REPOSITORY INFORMATION:
{json.dumps(repository_info, indent=2, default=str)}

FILE STRUCTURE:
{json.dumps(file_structure, indent=2, default=str)}

FILE CONTENTS:
{json.dumps(file_contents, indent=2, default=str)}

RULES:

1. Identify technologies from source code, imports, dependencies,
   configuration, and repository files.
2. Categorize technologies into languages, backend, frontend,
   database, authentication, AI/RAG, infrastructure, and testing.
3. Distinguish declared dependencies from packages actually used.
4. Report versions only when verified; otherwise use null.
5. Include evidence_files and confidence for every technology.
6. Use only actual repository paths. Never invent files, technologies,
   versions, coding patterns, or implementation details.
7. Describe the architecture and the responsibilities of important
   files based on available evidence.
8. Recommend feature-specific files to modify or create, explaining
   the reason and confidence for each recommendation.
9. Identify only evidence-based risks and missing information.
10. Never expose API keys, tokens, passwords, or other secrets.
11. Return exactly one valid JSON object without Markdown or
    additional explanatory text. The result must parse with json.loads().
12. Follow the schema exactly. Use empty arrays for missing lists
    and null for unknown scalar values.

REQUIRED JSON SCHEMA:

{{
  "technologies": [],
  "technology_profile": {{
    "languages": [],
    "backend": [],
    "frontend": [],
    "database": [],
    "authentication": [],
    "ai_and_rag": [],
    "infrastructure": [],
    "testing": []
  }},
  "architecture": "",
  "backend": "",
  "frontend": "",
  "database": "",
  "authentication": "",
  "testing": "",
  "important_files": [],
  "coding_patterns": [],
  "feature_file_recommendations": {{
    "files_to_modify": [],
    "files_to_create": []
  }},
  "risks": []
}}

SCHEMA REQUIREMENTS:

- Each technology object must contain:
  {{
    "name": "Technology name",
    "version": null,
    "evidence_files": [],
    "confidence": "high"
  }}

- Each important file must contain:
  {{
    "path": "actual/repository/path",
    "purpose": "File responsibility",
    "confidence": "high"
  }}

- Each feature file recommendation must contain:
  {{
    "path": "actual/repository/path",
    "reason": "Why the file is relevant",
    "confidence": "medium"
  }}

- Confidence must be "high", "medium", or "low".
- The technologies array must contain unique, evidence-supported names.
- Keep general technology analysis separate from feature recommendations.
- Do not claim that the requested feature has been implemented.
- If repository evidence is insufficient, state the limitation.
"""
        response = await self.llm.ainvoke([HumanMessage(content=prompt)])
        content = response.content

        if isinstance(content, list):
            text_blocks = []
            for block in content:
                if isinstance(block, str):
                    text_blocks.append(block)
                elif isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text")
                    if isinstance(text, str):
                        text_blocks.append(text)
                elif getattr(block, "type", None) == "text":
                    text = getattr(block, "text", None)
                    if isinstance(text, str):
                        text_blocks.append(text)
            content = "\n".join(text_blocks)

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Project Analyzer returned no text content.")

        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1 or end < start:
            raise ValueError("Project Analyzer returned no JSON object.")

        candidate = content[start : end + 1]
        try:
            result = json.loads(candidate)
        except json.JSONDecodeError:
            try:
                result = ast.literal_eval(candidate)
            except (SyntaxError, ValueError) as literal_error:
                raise ValueError(
                    "Project Analyzer returned an invalid JSON object."
                ) from literal_error

        if not isinstance(result, dict):
            raise ValueError("Project Analyzer response must be a JSON object.")

        return result

    def _normalize_file_structure(self, file_structure: Any) -> list[str]:
        if isinstance(file_structure, list):
            result = []
            for item in file_structure:
                if isinstance(item, str):
                    result.append(item)
                elif isinstance(item, dict):
                    path = item.get("path") or item.get("name")
                    if isinstance(path, str):
                        result.append(path)
            return result

        if isinstance(file_structure, dict):
            return self._normalize_file_structure(file_structure.get("files", []))

        return []
