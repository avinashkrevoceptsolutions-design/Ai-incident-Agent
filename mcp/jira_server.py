import asyncio
import json
import logging
import os

from dotenv import load_dotenv
from jira import JIRA
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool


load_dotenv()

logger = logging.getLogger("jira_mcp_server")
JIRA_URL_ENV = "JIRA_URL"
JIRA_EMAIL_ENV = "JIRA_EMAIL"
JIRA_API_TOKEN_ENV = "JIRA_API_TOKEN"
JIRA_PROJECT_KEY_ENV = "JIRA_PROJECT_KEY"

jira_client = None
server = Server("Jira Incident Tracking", version="1.0.0")


def _safe_error(error: Exception) -> str:
    message = str(error) or type(error).__name__
    for name in (JIRA_EMAIL_ENV, JIRA_API_TOKEN_ENV):
        secret = os.getenv(name)
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def get_jira_config() -> dict[str, str]:
    config = {
        JIRA_URL_ENV: os.getenv(JIRA_URL_ENV),
        JIRA_EMAIL_ENV: os.getenv(JIRA_EMAIL_ENV),
        JIRA_API_TOKEN_ENV: os.getenv(JIRA_API_TOKEN_ENV),
        JIRA_PROJECT_KEY_ENV: os.getenv(JIRA_PROJECT_KEY_ENV),
    }
    missing = [name for name, value in config.items() if not value]
    if missing:
        raise ValueError(
            "Jira configuration is missing required environment "
            f"variables: {', '.join(missing)}."
        )
    return config


def get_jira_client():
    global jira_client

    if jira_client is not None:
        return jira_client

    config = get_jira_config()
    jira_client = JIRA(
        server=config[JIRA_URL_ENV],
        basic_auth=(
            config[JIRA_EMAIL_ENV],
            config[JIRA_API_TOKEN_ENV],
        ),
    )
    return jira_client


def _issue_url(issue_key: str) -> str:
    jira_url = os.getenv(JIRA_URL_ENV, "").rstrip("/")
    return f"{jira_url}/browse/{issue_key}"


def _to_adf(text: str) -> dict:
    paragraphs = [
        {
            "type": "paragraph",
            "content": [{"type": "text", "text": line}],
        }
        for line in text.splitlines()
    ]
    if not paragraphs:
        paragraphs = [{"type": "paragraph", "content": []}]
    return {
        "type": "doc",
        "version": 1,
        "content": paragraphs,
    }


def _description_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get("type") == "text":
            return str(value.get("text", ""))
        content = "".join(
            _description_text(item) for item in value.get("content", [])
        )
        if value.get("type") == "paragraph":
            return f"{content}\n"
        return content
    if isinstance(value, list):
        return "".join(_description_text(item) for item in value)
    return ""


def _require_arguments(arguments: dict, required: tuple[str, ...]) -> None:
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object.")

    missing = [
        name
        for name in required
        if not isinstance(arguments.get(name), str)
        or not arguments[name].strip()
    ]
    if missing:
        raise ValueError(
            f"Missing or empty required argument(s): {', '.join(missing)}."
        )


def create_incident(
    incident_id: str,
    summary: str,
    description: str,
    severity: str,
    service: str,
    environment: str,
) -> dict:
    """Create a Jira issue with the incident's initial report."""

    arguments = {
        "incident_id": incident_id,
        "summary": summary,
        "description": description,
        "severity": severity,
        "service": service,
        "environment": environment,
    }
    _require_arguments(
        arguments,
        (
            "incident_id",
            "summary",
            "description",
            "severity",
            "service",
            "environment",
        ),
    )

    logger.info("Creating Jira incident: %s", incident_id)
    jira = get_jira_client()
    issue = jira.create_issue(
        fields={
            "project": {"key": os.environ[JIRA_PROJECT_KEY_ENV]},
            "summary": f"[{incident_id}] {summary}",
            "description": _to_adf(
                "\n".join(
                    (
                        f"Incident ID: {incident_id}",
                        f"Severity: {severity}",
                        f"Service: {service}",
                        f"Environment: {environment}",
                        "",
                        "Description:",
                        description,
                    )
                )
            ),
            "issuetype": {"name": "Task"},
        }
    )
    logger.info("Jira issue created: %s", issue.key)
    return {
        "success": True,
        "incident_id": incident_id,
        "issue_key": issue.key,
        "issue_url": _issue_url(issue.key),
    }


def update_incident(issue_key: str, description: str) -> dict:
    """Replace the Jira issue description with current investigation details."""

    _require_arguments(
        {"issue_key": issue_key, "description": description},
        ("issue_key", "description"),
    )
    logger.info("Updating Jira issue: %s", issue_key)
    jira = get_jira_client()
    issue = jira.issue(issue_key)
    issue.update(fields={"description": _to_adf(description)})
    logger.info("Jira update successful: %s", issue_key)
    return {
        "success": True,
        "issue_key": issue_key,
        "issue_url": _issue_url(issue_key),
    }


def add_incident_comment(issue_key: str, comment: str) -> dict:
    """Add a comment to a Jira incident."""

    _require_arguments(
        {"issue_key": issue_key, "comment": comment},
        ("issue_key", "comment"),
    )
    get_jira_client().add_comment(issue_key, comment)
    return {"success": True, "issue_key": issue_key}


def get_incident(issue_key: str) -> dict:
    """Return the main fields of a Jira incident."""

    _require_arguments({"issue_key": issue_key}, ("issue_key",))
    issue = get_jira_client().issue(
        issue_key,
        fields="summary,status,description",
    )
    return {
        "issue_key": issue.key,
        "summary": issue.fields.summary,
        "status": issue.fields.status.name,
        "description": _description_text(issue.fields.description).strip(),
        "url": _issue_url(issue.key),
    }


def transition_incident(issue_key: str, transition_name: str) -> dict:
    """Transition a Jira incident by its displayed transition name."""

    _require_arguments(
        {
            "issue_key": issue_key,
            "transition_name": transition_name,
        },
        ("issue_key", "transition_name"),
    )
    jira = get_jira_client()
    transitions = jira.transitions(issue_key)
    transition = next(
        (
            item
            for item in transitions
            if item.get("name", "").casefold()
            == transition_name.casefold()
        ),
        None,
    )
    if transition is None:
        available = ", ".join(
            item.get("name", "")
            for item in transitions
            if item.get("name")
        )
        message = f"Transition '{transition_name}' is not available."
        if available:
            message += f" Available transitions: {available}."
        return {"error": message}

    jira.transition_issue(issue_key, transition["id"])
    return {
        "success": True,
        "issue_key": issue_key,
        "transition": transition["name"],
    }


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="create_incident",
            description="Create a Jira issue for a new AI incident.",
            inputSchema={
                "type": "object",
                "properties": {
                    "incident_id": {"type": "string"},
                    "summary": {"type": "string"},
                    "description": {"type": "string"},
                    "severity": {"type": "string"},
                    "service": {"type": "string"},
                    "environment": {"type": "string"},
                },
                "required": [
                    "incident_id",
                    "summary",
                    "description",
                    "severity",
                    "service",
                    "environment",
                ],
            },
        ),
        Tool(
            name="update_incident",
            description="Update a Jira incident with investigation details.",
            inputSchema={
                "type": "object",
                "properties": {
                    "issue_key": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["issue_key", "description"],
            },
        ),
        Tool(
            name="add_incident_comment",
            description="Add a comment to a Jira incident.",
            inputSchema={
                "type": "object",
                "properties": {
                    "issue_key": {"type": "string"},
                    "comment": {"type": "string"},
                },
                "required": ["issue_key", "comment"],
            },
        ),
        Tool(
            name="get_incident",
            description="Get the status and details of a Jira incident.",
            inputSchema={
                "type": "object",
                "properties": {"issue_key": {"type": "string"}},
                "required": ["issue_key"],
            },
        ),
        Tool(
            name="transition_incident",
            description="Move a Jira incident using an available transition.",
            inputSchema={
                "type": "object",
                "properties": {
                    "issue_key": {"type": "string"},
                    "transition_name": {"type": "string"},
                },
                "required": ["issue_key", "transition_name"],
            },
        ),
    ]


def _text_content(result: dict) -> list[TextContent]:
    return [
        TextContent(
            type="text",
            text=json.dumps(result, default=str),
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object.")

        required_arguments = {
            "create_incident": (
                "incident_id",
                "summary",
                "description",
                "severity",
                "service",
                "environment",
            ),
            "update_incident": ("issue_key", "description"),
            "add_incident_comment": ("issue_key", "comment"),
            "get_incident": ("issue_key",),
            "transition_incident": ("issue_key", "transition_name"),
        }
        if name in required_arguments:
            _require_arguments(arguments, required_arguments[name])

        if name == "create_incident":
            result = await asyncio.to_thread(create_incident, **arguments)
        elif name == "update_incident":
            result = await asyncio.to_thread(update_incident, **arguments)
        elif name == "add_incident_comment":
            result = await asyncio.to_thread(
                add_incident_comment,
                **arguments,
            )
        elif name == "get_incident":
            result = await asyncio.to_thread(get_incident, **arguments)
        elif name == "transition_incident":
            result = await asyncio.to_thread(
                transition_incident,
                **arguments,
            )
        else:
            raise ValueError(f"Unknown tool: {name}")

        return _text_content(result)
    except Exception as exc:
        error = _safe_error(exc)
        logger.error("Jira tool %s failed: %s", name, error)
        return _text_content({"error": error})


async def main() -> None:
    try:
        get_jira_config()
    except Exception as exc:
        logger.error("Jira startup validation failed: %s", _safe_error(exc))

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
