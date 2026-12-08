import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException
from langchain_anthropic.chat_models import AnthropicAuthenticationError

from app.api import feature


class FeatureApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_feature_reports_invalid_anthropic_key(self):
        auth_error = AnthropicAuthenticationError(
            "invalid x-api-key",
            response=Mock(),
            body={"error": {"message": "invalid x-api-key"}},
        )

        with (
            patch.dict(
                os.environ,
                {"GITHUB_OWNER": "example", "GITHUB_REPO": "repo"},
            ),
            patch.object(
                feature.feature_graph,
                "ainvoke",
                new=AsyncMock(side_effect=auth_error),
            ),
        ):
            with self.assertRaises(HTTPException) as raised:
                await feature.create_feature(
                    feature.FeatureRequest(
                        feature_description="Add password reset.",
                        service="auth",
                    )
                )

        self.assertEqual(raised.exception.status_code, 502)
        self.assertIn(
            "valid ANTHROPIC_API_KEY",
            raised.exception.detail,
        )
