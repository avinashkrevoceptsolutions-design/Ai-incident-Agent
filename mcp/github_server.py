import asyncio
from io import BytesIO
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile
from dotenv import load_dotenv
from github import Auth, Github
from github.GithubException import UnknownObjectException
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

load_dotenv()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_OWNER = os.getenv("GITHUB_OWNER")
GITHUB_REPO = os.getenv("GITHUB_REPO")
INCIDENT_TEST_WORKFLOW = "incident-tests.yml"


if not GITHUB_TOKEN:
    raise ValueError("GITHUB_TOKEN is not configured")

if not GITHUB_OWNER:
    raise ValueError("GITHUB_OWNER is not configured")

if not GITHUB_REPO:
    raise ValueError("GITHUB_REPO is not configured")


github = Github(auth=Auth.Token(GITHUB_TOKEN))

repository = github.get_repo(
    f"{GITHUB_OWNER}/{GITHUB_REPO}"
)


server = Server("GitHub Incident Investigation", version="1.0.0")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [                         
        Tool(
            name="get_repository",
            description="Get basic information about the GitHub repository.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="list_files",
            description="List files in the GitHub repository path.",
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "default": ""},
                    "branch": {"type": "string"},
                },
            },
        ),
        Tool(
            name="get_file",
            description="Read a file from the GitHub repository.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "branch": {"type": "string"},
                },
                "required": ["file_path"],
            },
        ),
        Tool(
            name="search_code",
            description="Search source code in the GitHub repository.",
            inputSchema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        ),
        Tool(
            name="get_recent_commits",
            description="Get recent commits from the GitHub repository.",
            inputSchema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 10}},
            },
        ),
        Tool(
            name="get_commit_diff",
            description=(
                "Get a commit diff and the files changed by that commit."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sha": {"type": "string"},
                },
                "required": ["sha"],
            },
        ),
        Tool(
            name="run_tests",
            description="Dispatch the incident test workflow on a branch.",
            inputSchema={
                "type": "object",
                "properties": {
                    "branch": {"type": "string"},
                    "incident_id": {"type": "string"},
                },
                "required": ["branch", "incident_id"],
            },
        ),
        Tool(
            name="get_test_run",
            description="Get the Actions test run for an incident and branch.",
            inputSchema={
                "type": "object",
                "properties": {
                    "branch": {"type": "string"},
                    "incident_id": {"type": "string"},
                },
                "required": ["branch", "incident_id"],
            },
        ),
        Tool(
            name="get_test_logs",
            description="Download logs for a GitHub Actions test run.",
            inputSchema={
                "type": "object",
                "properties": {"run_id": {"type": "integer"}},
                "required": ["run_id"],
            },
        ),
        Tool(
            name="create_branch",
            description="Create a new branch from the repository default branch.",
            inputSchema={
                "type": "object",
                "properties": {"branch_name": {"type": "string"}},
                "required": ["branch_name"],
            },
        ),
        Tool(
            name="update_file",
            description="Update an existing file on a repository branch.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "content": {"type": "string"},
                    "commit_message": {"type": "string"},
                    "branch": {"type": "string"},
                },
                "required": [
                    "file_path",
                    "content",
                    "commit_message",
                    "branch",
                ],
            },
        ),
        Tool(
            name="create_pull_request",
            description="Create a pull request into the repository default branch.",
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "head_branch": {"type": "string"},
                },
                "required": ["title", "body", "head_branch"],
            },
        ),
    ]


def get_repository() -> dict:
    """Get basic information about the GitHub repository."""

    return {
        "name": repository.full_name,
        "description": repository.description,
        "default_branch": repository.default_branch,
        "url": repository.html_url,
    }


def list_files(path: str = "", branch: str | None = None) -> list[dict]:
    """List repository files recursively, optionally under a path."""

    branch = branch or repository.default_branch
    tree = repository.get_git_tree(branch, recursive=True)
    prefix = path.strip("/")

    return [
        {"path": item.path, "type": item.type}
        for item in tree.tree
        if item.type == "blob"
        and (not prefix or item.path.startswith(f"{prefix}/"))
    ]


def get_file(  file_path: str,  branch: str | None = None,) -> dict:
    """
    Read a file from the GitHub repository.
    """

    branch = branch or repository.default_branch

    content = repository.get_contents(
        file_path,
        ref=branch
    )

    if isinstance(content, list):
        return {
            "error": "The provided path is a directory."
        }

    decoded_content = content.decoded_content.decode(
        "utf-8"
    )

    return {
        "path": content.path,
        "content": decoded_content,
        "branch": branch,
    }


def search_code( query: str) -> list[dict]:
    """
    Search source code in the GitHub repository.
    """

    results = github.search_code(
        query=f"{query} repo:{repository.full_name}"
    )

    matches = []

    for item in results:
        matches.append(
            {
                "path": item.path,
                "name": item.name,
                "url": item.html_url,
            }
        )

        if len(matches) >= 10:
            break

    return matches


def get_recent_commits( limit: int = 10) -> list[dict]:
    """
    Get recent commits from the repository.
    """
    commits = repository.get_commits()

    results = []

    for commit in commits:

        results.append(
            {
                "sha": commit.sha,
                "message": commit.commit.message,
                "author": (
                    commit.commit.author.name
                    if commit.commit.author
                    else None
                ),
                "date": (
                    commit.commit.author.date.isoformat()
                    if commit.commit.author
                    else None
                ),
            }
        )

        if len(results) >= limit:
            break

    return results


def get_commit_diff(sha: str) -> dict:
    """Get a commit patch and its changed files."""

    commit = repository.get_commit(sha)
    changed_files = []

    for file in commit.files:
        changed_files.append(
            {
                "filename": file.filename,
                "status": file.status,
                "additions": file.additions,
                "deletions": file.deletions,
                "changes": file.changes,
                "patch": file.patch or "",
            }
        )

    return {
        "sha": commit.sha,
        "message": commit.commit.message,
        "changed_files": changed_files,
    }


def github_api_request(path: str, method: str = "GET", payload=None):
    url = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/{path}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        url,
        data=body,
        headers={                                                                     
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AI-Incident-Agent",
        },
        method=method,
    )
    try:
        with urlopen(request, timeout=30) as response:
            response_body = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub Actions API returned HTTP {exc.code}: {detail}"
        ) from exc

    if not response_body:
        return None
    return json.loads(response_body.decode("utf-8"))


def run_tests(branch: str, incident_id: str) -> dict:
    github_api_request(
        f"actions/workflows/{INCIDENT_TEST_WORKFLOW}/dispatches",
        method="POST",
        payload={
            "ref": branch,
            "inputs": {"incident_id": incident_id},
        },
    )
    return {
        "success": True,
        "branch": branch,
        "incident_id": incident_id,
    }


def get_test_run(branch: str, incident_id: str) -> dict:
    query = urlencode(
        {"branch": branch, "event": "workflow_dispatch", "per_page": 100}
    )
    response = github_api_request(
        f"actions/workflows/{INCIDENT_TEST_WORKFLOW}/runs?{query}"
    )
    expected_title = f"Incident test - {incident_id}"
    runs = response.get("workflow_runs", []) if response else []
    matching_runs = [
        run for run in runs
        if run.get("head_branch") == branch
        and run.get("display_title") == expected_title
    ]
    if not matching_runs:
        return {"found": False}

    run = max(matching_runs, key=lambda item: item.get("run_number", 0))
    return {
        "found": True,
        "run_id": run["id"],
        "status": run["status"],
        "conclusion": run.get("conclusion"),
    }


def get_test_logs(run_id: int) -> dict:
    path = f"actions/runs/{run_id}/logs"
    request = Request(
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AI-Incident-Agent",
        },
    )
    try:
        with urlopen(request, timeout=60) as response:
            archive_data = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub Actions logs returned HTTP {exc.code}: {detail}"
        ) from exc

    with ZipFile(BytesIO(archive_data)) as archive:
        log_files = [
            archive.read(name).decode("utf-8", errors="replace")
            for name in archive.namelist()
            if not name.endswith("/")
        ]
    return {"run_id": run_id, "logs": "\n\n".join(log_files)}


def create_branch(branch_name: str) -> dict:
    """Create a branch from the repository default branch."""

    default_branch = repository.get_branch(repository.default_branch)
    repository.create_git_ref(
        ref=f"refs/heads/{branch_name}",
        sha=default_branch.commit.sha,
    )

    return {"success": True, "branch": branch_name}


def update_file(file_path: str,content: str, commit_message: str, branch: str,) -> dict:
    """Update an existing file on a repository branch."""

    try:
        existing_file = repository.get_contents(file_path, ref=branch)
    except UnknownObjectException:
        result = repository.create_file(
            path=file_path,
            message=commit_message,
            content=content,
            branch=branch,
        )
        return {
            "success": True,
            "path": file_path,
            "commit_sha": result["commit"].sha,
            "branch": branch,
        }

    if isinstance(existing_file, list):
        raise ValueError("The provided path is a directory.")

    result = repository.update_file(
        path=file_path,
        message=commit_message,
        content=content,
        sha=existing_file.sha,
        branch=branch,
    )

    return {
        "success": True,
        "path": file_path,
        "commit_sha": result["commit"].sha,
        "branch": branch,
    }


def create_pull_request(title: str, body: str, head_branch: str,) -> dict:
    """Create a pull request into the repository default branch."""

    pull_request = repository.create_pull(
        title=title,
        body=body,
        head=head_branch,
        base=repository.default_branch,
    )

    return {
        "success": True,
        "number": pull_request.number,
        "url": pull_request.html_url,
    }


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "get_repository":
            result = get_repository()
        elif name == "list_files":
            result = list_files(**arguments)
        elif name == "get_file":
            result = get_file(**arguments)
        elif name == "search_code":
            result = search_code(**arguments)
        elif name == "get_recent_commits":
            result = get_recent_commits(**arguments)
        elif name == "get_commit_diff":
            result = get_commit_diff(**arguments)
        elif name == "run_tests":
            result = run_tests(**arguments)
        elif name == "get_test_run":
            result = get_test_run(**arguments)
        elif name == "get_test_logs":
            result = get_test_logs(**arguments)
        elif name == "create_branch":
            result = create_branch(**arguments)
        elif name == "update_file":
            result = update_file(**arguments)
        elif name == "create_pull_request":
            result = create_pull_request(**arguments)
        else:
            raise ValueError(f"Unknown tool: {name}")

        return [
            TextContent(
                type="text",
                text=json.dumps(result, default=str),
            )
        ]
    except Exception as exc:
        return [
            TextContent(
                type="text",
                text=json.dumps({"error": str(exc)}),
            )
        ]


async def main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())

