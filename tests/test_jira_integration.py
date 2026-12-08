import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.agents import jira_agent as jira_agent_module


ROOT = Path(__file__).resolve().parents[1]
SERVER_PATH = ROOT / "mcp" / "jira_server.py"
SPEC = importlib.util.spec_from_file_location("jira_mcp_server", SERVER_PATH)
jira_server = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = jira_server
SPEC.loader.exec_module(jira_server)


def decode_tool_response(response):
    return json.loads(response[0].text)


class FakeIssue:
    def __init__(self, key="INC-123"):
        self.key = key
        self.fields = SimpleNamespace(
            summary="Payment failure",
            status=SimpleNamespace(name="Open"),
            description={
                "type": "doc",
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": "Incident details"}],
                    }
                ],
            },
        )
        self.update = Mock()


class JiraServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.issue = FakeIssue()
        self.client = Mock()
        self.client.create_issue.return_value = self.issue
        self.client.issue.return_value = self.issue
        self.client.transitions.return_value = [
            {"id": "31", "name": "Start Progress"}
        ]
        jira_server.jira_client = self.client

    async def test_server_starts_with_stdio_transport(self):
        class StdioContext:
            async def __aenter__(self):
                return "reader", "writer"

            async def __aexit__(self, exc_type, exc, traceback):
                return False

        with (
            patch.object(jira_server, "get_jira_config"),
            patch.object(
                jira_server,
                "stdio_server",
                return_value=StdioContext(),
            ),
            patch.object(jira_server.server, "run", new_callable=AsyncMock) as run,
        ):
            await jira_server.main()

        run.assert_awaited_once()
        self.assertEqual(run.await_args.args[:2], ("reader", "writer"))

    async def test_all_jira_tools_are_registered(self):
        tools = await jira_server.list_tools()
        self.assertEqual(
            {tool.name for tool in tools},
            {
                "create_incident",
                "update_incident",
                "add_incident_comment",
                "get_incident",
                "transition_incident",
            },
        )
        create_tool = next(
            tool for tool in tools if tool.name == "create_incident"
        )
        self.assertEqual(
            set(create_tool.inputSchema["required"]),
            {
                "incident_id",
                "summary",
                "description",
                "severity",
                "service",
                "environment",
            },
        )

    async def test_create_incident_rejects_missing_arguments(self):
        result = decode_tool_response(
            await jira_server.call_tool("create_incident", {})
        )
        self.assertIn("incident_id", result["error"])
        self.client.create_issue.assert_not_called()

    async def test_create_incident_creates_readable_issue(self):
        with patch.dict(
            "os.environ",
            {
                "JIRA_URL": "https://example.atlassian.net",
                "JIRA_PROJECT_KEY": "INC",
            },
        ):
            result = decode_tool_response(
                await jira_server.call_tool(
                    "create_incident",
                    {
                        "incident_id": "INC-001",
                        "summary": "Payment failure",
                        "description": "Payments are failing.",
                        "severity": "high",
                        "service": "payments",
                        "environment": "production",
                    },
                )
            )

        self.assertTrue(result["success"])
        self.assertEqual(result["issue_key"], "INC-123")
        self.assertEqual(
            result["issue_url"],
            "https://example.atlassian.net/browse/INC-123",
        )
        fields = self.client.create_issue.call_args.kwargs["fields"]
        self.assertIn("Incident ID: INC-001", json.dumps(fields["description"]))

    async def test_update_comment_get_and_transition_tools(self):
        update = decode_tool_response(
            await jira_server.call_tool(
                "update_incident",
                {"issue_key": "INC-123", "description": "Root cause found."},
            )
        )
        comment = decode_tool_response(
            await jira_server.call_tool(
                "add_incident_comment",
                {"issue_key": "INC-123", "comment": "Tests passed."},
            )
        )
        incident = decode_tool_response(
            await jira_server.call_tool(
                "get_incident",
                {"issue_key": "INC-123"},
            )
        )
        transition = decode_tool_response(
            await jira_server.call_tool(
                "transition_incident",
                {
                    "issue_key": "INC-123",
                    "transition_name": "start progress",
                },
            )
        )

        self.assertTrue(update["success"])
        self.assertTrue(comment["success"])
        self.assertEqual(incident["status"], "Open")
        self.assertEqual(incident["description"], "Incident details")
        self.assertEqual(transition["transition"], "Start Progress")
        self.issue.update.assert_called_once()
        self.client.add_comment.assert_called_once_with(
            "INC-123",
            "Tests passed.",
        )
        self.client.transition_issue.assert_called_once_with("INC-123", "31")

    async def test_missing_transition_returns_clear_error(self):
        self.client.transitions.return_value = [{"id": "31", "name": "Start Progress"}]
        result = decode_tool_response(
            await jira_server.call_tool(
                "transition_incident",
                {
                    "issue_key": "INC-123",
                    "transition_name": "Resolve",
                },
            )
        )
        self.assertIn("not available", result["error"])
        self.client.transition_issue.assert_not_called()

    async def test_invalid_tool_name_returns_error(self):
        result = decode_tool_response(
            await jira_server.call_tool("unknown_tool", {})
        )
        self.assertIn("Unknown tool", result["error"])

    async def test_configuration_errors_are_reported_without_crashing(self):
        jira_server.jira_client = None
        with patch.dict("os.environ", {}, clear=True):
            result = decode_tool_response(
                await jira_server.call_tool(
                    "get_incident",
                    {"issue_key": "INC-123"},
                )
            )
        self.assertIn("JIRA_URL", result["error"])

    async def test_authentication_errors_are_reported_and_redacted(self):
        jira_server.jira_client = None
        with (
            patch.dict(
                "os.environ",
                {
                    "JIRA_URL": "https://example.atlassian.net",
                    "JIRA_EMAIL": "agent@example.com",
                    "JIRA_API_TOKEN": "jira-secret-token",
                    "JIRA_PROJECT_KEY": "INC",
                },
            ),
            patch.object(
                jira_server,
                "JIRA",
                side_effect=RuntimeError(
                    "Authentication failed for jira-secret-token"
                ),
            ),
        ):
            result = decode_tool_response(
                await jira_server.call_tool(
                    "get_incident",
                    {"issue_key": "INC-123"},
                )
            )

        self.assertIn("Authentication failed", result["error"])
        self.assertNotIn("jira-secret-token", result["error"])


class FakeMcpTool:
    def __init__(self, name, result):
        self.name = name
        self.ainvoke = AsyncMock(return_value=result)


class JiraAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent_creates_ticket_and_stores_issue_details(self):
        create_tool = FakeMcpTool(
            "create_incident",
            {
                "success": True,
                "issue_key": "INC-123",
                "issue_url": "https://example.atlassian.net/browse/INC-123",
            },
        )
        state = {
            "incident_id": "INC-001",
            "title": "Payment failure",
            "description": "Payments are failing.",
            "severity": "high",
            "service": "payments",
            "environment": "production",
        }
        with patch.object(
            jira_agent_module,
            "get_jira_tools",
            new=AsyncMock(return_value=[create_tool]),
        ):
            result = await jira_agent_module.jira_agent(state)

        self.assertEqual(result["jira_status"], "CREATED")
        self.assertEqual(result["jira_issue_key"], "INC-123")
        self.assertEqual(
            result["jira_url"],
            "https://example.atlassian.net/browse/INC-123",
        )
        self.assertEqual(
            create_tool.ainvoke.await_args.args[0]["incident_id"],
            "INC-001",
        )

    async def test_agent_updates_issue_and_adds_test_comment(self):
        update_tool = FakeMcpTool(
            "update_incident",
            {
                "success": True,
                "issue_key": "INC-123",
                "issue_url": "https://example.atlassian.net/browse/INC-123",
            },
        )
        comment_tool = FakeMcpTool(
            "add_incident_comment",
            {"success": True, "issue_key": "INC-123"},
        )
        state = {
            "incident_id": "INC-001",
            "jira_issue_key": "INC-123",
            "jira_url": "https://example.atlassian.net/browse/INC-123",
            "root_cause": "Connection pool exhausted.",
            "proposed_fix": "Close connections after each request.",
            "test_status": "PASSED",
            "test_summary": "All tests passed.",
        }
        with patch.object(
            jira_agent_module,
            "get_jira_tools",
            new=AsyncMock(return_value=[update_tool, comment_tool]),
        ):
            result = await jira_agent_module.jira_agent(state)

        self.assertEqual(result["jira_status"], "UPDATED")
        description = update_tool.ainvoke.await_args.args[0]["description"]
        self.assertIn("Connection pool exhausted.", description)
        self.assertIn("Close connections after each request.", description)
        comment = comment_tool.ainvoke.await_args.args[0]["comment"]
        self.assertIn("PASSED", comment)
        self.assertIn("All tests passed.", comment)

    async def test_agent_records_mcp_failure_without_raising(self):
        create_tool = FakeMcpTool(
            "create_incident",
            {"error": "Jira unavailable"},
        )
        state = {"incident_id": "INC-001", "title": "Payment failure"}
        with patch.object(
            jira_agent_module,
            "get_jira_tools",
            new=AsyncMock(return_value=[create_tool]),
        ):
            result = await jira_agent_module.jira_agent(state)

        self.assertEqual(result["jira_status"], "FAILED")
        self.assertIn("Jira unavailable", result["jira_error"])

    async def test_agent_records_mcp_connection_failure_without_raising(self):
        with patch.object(
            jira_agent_module,
            "get_jira_tools",
            new=AsyncMock(side_effect=RuntimeError("MCP server disconnected")),
        ):
            result = await jira_agent_module.jira_agent(
                {"incident_id": "INC-001"}
            )

        self.assertEqual(result["jira_status"], "FAILED")
        self.assertIn("MCP server disconnected", result["jira_error"])


if __name__ == "__main__":
    unittest.main()
