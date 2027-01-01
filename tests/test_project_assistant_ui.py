import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "frontend" / "app.py"


class ProjectAssistantRoutingTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(APP_PATH))
        self.app.session_state["token"] = "test-token"
        self.app.session_state["role"] = "engineer"
        self.app.session_state["username"] = "ui-test"
        self.app.session_state["workspace_page"] = "Project Assistant"

    @staticmethod
    def _response(answer, evidence_paths=None):
        response = Mock(status_code=200, text="")
        response.json.return_value = {
            "answer": answer,
            "evidence_paths": evidence_paths or [],
        }
        return response

    @patch("requests.request")
    def test_repository_questions_use_repo_evidence_and_show_citations(self, request):
        request.return_value = self._response(
            "This project detects railway cracks.", ["README.md", "main.py"]
        )
        self.app.run()
        self.app.text_input(key="project_assistant_repository").set_value(
            "https://github.com/example/railway-crack-detection"
        )
        self.app.text_area(key="project_assistant_prompt").set_value(
            "Guide me to explain the project"
        )
        self.app.run()
        self.app.button(key="project_assistant_submit").click().run()

        request.assert_called_once()
        args, kwargs = request.call_args
        self.assertEqual(args[:2], ("POST", "http://localhost:8000/api/github/chat"))
        self.assertEqual(
            kwargs["json"],
            {
                "repository_url": "https://github.com/example/railway-crack-detection",
                "question": "Guide me to explain the project",
                "language": "English",
                "level": "beginner",
            },
        )
        self.assertTrue(kwargs["headers"]["Authorization"].startswith("Bearer "))
        self.assertIn(
            "Repository evidence: README.md, main.py",
            [item.value for item in self.app.caption],
        )

    @patch("requests.request")
    def test_questions_without_repo_use_local_assistant(self, request):
        request.return_value = self._response("Here is a general answer.")
        self.app.run()
        self.app.text_area(key="project_assistant_prompt").set_value(
            "How should I explain a project?"
        )
        self.app.run()
        self.app.button(key="project_assistant_submit").click().run()

        args, kwargs = request.call_args
        self.assertEqual(args[:2], ("POST", "http://localhost:8000/api/project/assist"))
        self.assertEqual(
            kwargs["json"],
            {"message": "How should I explain a project?", "language": "English"},
        )


if __name__ == "__main__":
    unittest.main()
