import tempfile
import unittest
from pathlib import Path

from ai.rag import build_project_knowledge_base, retrieve_relevant_chunks


class ProjectContextTests(unittest.TestCase):
    def test_source_file_is_included_and_readme_is_not_the_only_context(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text("A README description", encoding="utf-8")
            (root / "app.py").write_text(
                "@app.get('/health')\ndef health():\n    return {'status': 'ok'}\n",
                encoding="utf-8",
            )
            (root / ".env").write_text("GEMINI_API_KEY=secret-value", encoding="utf-8")

            kb = build_project_knowledge_base(
                str(root),
                readme_text="A README description",
                analysis_summary="Project: Test API",
            )
            combined = "\n".join(chunk["text"] for chunk in kb)
            combined_sources = "\n".join(chunk["source"] for chunk in kb)

            self.assertIn("/health", combined)
            self.assertIn("Project file: app.py", combined_sources)
            self.assertNotIn("secret-value", combined)
            self.assertNotIn("Project file: .env", combined_sources)

    def test_retrieval_returns_project_source_for_route_question(self):
        knowledge = [
            {"source": "README", "text": "A web application"},
            {"source": "Project file: routes.py", "text": "@app.get('/orders') def list_orders(): return orders"},
        ]
        relevant = retrieve_relevant_chunks("Which API route lists orders?", knowledge)
        self.assertTrue(relevant)
        self.assertIn("routes.py", relevant[0]["source"])


if __name__ == "__main__":
    unittest.main()
