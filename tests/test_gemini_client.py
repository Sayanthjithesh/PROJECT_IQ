import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai import gemini_client


class GeminiClientTests(unittest.TestCase):
    def test_missing_key_returns_setup_message_without_calling_model(self):
        with patch.object(gemini_client, "gemini_configured", return_value=False):
            with patch.object(gemini_client, "_get_client") as get_client:
                answer = gemini_client.generate_text("hello")

        self.assertIn("GEMINI_API_KEY", answer)
        get_client.assert_not_called()

    def test_retries_next_model_after_service_unavailable(self):
        model_api = Mock()
        model_api.generate_content.side_effect = [
            RuntimeError("503 service unavailable"),
            SimpleNamespace(text="Gemini response"),
        ]
        client = SimpleNamespace(models=model_api)
        with patch.object(gemini_client, "gemini_configured", return_value=True):
            with patch.object(gemini_client, "_get_client", return_value=client):
                with patch.object(gemini_client, "GEMINI_MODEL_NAME", "primary-model"):
                    with patch.object(gemini_client, "GEMINI_FALLBACK_MODEL_NAME", "backup-model"):
                        answer = gemini_client.generate_text(
                            "question",
                            system_instruction="You are helpful.",
                        )

        self.assertEqual(answer, "Gemini response")
        self.assertEqual(
            [call.kwargs["model"] for call in model_api.generate_content.call_args_list],
            ["primary-model", "backup-model"],
        )
        self.assertIn("You are helpful.\n\nquestion", model_api.generate_content.call_args_list[0].kwargs["contents"])
        self.assertEqual(model_api.generate_content.call_args_list[0].kwargs["config"].max_output_tokens, 1200)

    def test_retries_fallback_model_after_gateway_timeout(self):
        model_api = Mock()
        model_api.generate_content.side_effect = [
            RuntimeError("504 deadline_exceeded"),
            SimpleNamespace(text="Fallback answered"),
        ]
        client = SimpleNamespace(models=model_api)
        with patch.object(gemini_client, "gemini_configured", return_value=True):
            with patch.object(gemini_client, "_get_client", return_value=client):
                with patch.object(gemini_client, "GEMINI_MODEL_NAME", "slow-model"):
                    with patch.object(gemini_client, "GEMINI_FALLBACK_MODEL_NAME", "responsive-model"):
                        answer = gemini_client.generate_text("question")

        self.assertEqual(answer, "Fallback answered")
        self.assertEqual(model_api.generate_content.call_count, 2)

    def test_retries_next_model_when_primary_model_is_not_found(self):
        primary_error = RuntimeError("404 model not found")
        primary_error.code = 404
        model_api = Mock()
        model_api.generate_content.side_effect = [
            primary_error,
            SimpleNamespace(text="Fallback response"),
        ]
        client = SimpleNamespace(models=model_api)
        with patch.object(gemini_client, "gemini_configured", return_value=True):
            with patch.object(gemini_client, "_get_client", return_value=client):
                with patch.object(gemini_client, "GEMINI_MODEL_NAME", "unavailable-model"):
                    with patch.object(gemini_client, "GEMINI_FALLBACK_MODEL_NAME", "working-model"):
                        answer = gemini_client.generate_text("question")

        self.assertEqual(answer, "Fallback response")
        self.assertEqual(
            [call.kwargs["model"] for call in model_api.generate_content.call_args_list],
            ["unavailable-model", "working-model"],
        )

    def test_reaches_verified_flash_lite_after_configured_models_are_missing(self):
        primary_error = RuntimeError("404 model not found")
        primary_error.code = 404
        fallback_error = RuntimeError("404 model not found")
        fallback_error.code = 404
        model_api = Mock()
        model_api.generate_content.side_effect = [
            primary_error,
            fallback_error,
            SimpleNamespace(text="Verified fallback response"),
        ]
        client = SimpleNamespace(models=model_api)
        with patch.object(gemini_client, "gemini_configured", return_value=True):
            with patch.object(gemini_client, "_get_client", return_value=client):
                with patch.object(gemini_client, "GEMINI_MODEL_NAME", "missing-primary"):
                    with patch.object(gemini_client, "GEMINI_FALLBACK_MODEL_NAME", "missing-fallback"):
                        answer = gemini_client.generate_text("question")

        self.assertEqual(answer, "Verified fallback response")
        self.assertEqual(
            [call.kwargs["model"] for call in model_api.generate_content.call_args_list],
            ["missing-primary", "missing-fallback", "gemini-3.1-flash-lite"],
        )

    def test_quota_error_is_reported_without_repeating_request(self):
        model_api = Mock()
        model_api.generate_content.side_effect = RuntimeError("429 quota exceeded")
        client = SimpleNamespace(models=model_api)
        with patch.object(gemini_client, "gemini_configured", return_value=True):
            with patch.object(gemini_client, "_get_client", return_value=client):
                answer = gemini_client.generate_text("question")

        self.assertIn("quota", answer.lower())
        model_api.generate_content.assert_called_once()


if __name__ == "__main__":
    unittest.main()
