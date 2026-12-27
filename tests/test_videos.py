import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import api


class VideoTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(api, "ROOT", self.root))
        self.client = self.enterContext(TestClient(api.app))
        self.upload = {"file": ("paper.pdf", b"%PDF-test")}
        self.data = dict(language="ta-IN", mode="live", instruction="Explain methods")

    def test_invalid_requests(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}):
            self.assertEqual(self.client.post("/videos", data=self.data, files=self.upload).status_code, 503)
        for values in [dict(mode="preview"), dict(key="PMC1"), dict(language="xx")]:
            r = self.client.post("/videos", data=self.data | values, files=self.upload)
            self.assertEqual(r.status_code, 422)

    @patch("backend.jobs.render.render")
    @patch("backend.agent.post")
    @patch("backend.papers.extract", return_value=[{"text": "Example paper"}])
    @patch.dict("os.environ", dict(SARVAM_API_KEY="demo"))
    def test_translated_job(self, extract, post, render):
        def respond(url, headers, **params):
            self.assertTrue(url.startswith("https://api.sarvam.ai/"))
            self.assertEqual(headers["api-subscription-key"], "demo")
            if url.endswith("completions"):
                self.assertEqual(url, "https://api.sarvam.ai/v2/chat/completions")
                self.assertEqual(params["model"], "sarvam-105b")
                self.assertIn("Explain methods", params["messages"][1]["content"])
                content = json.dumps([dict(title="Test", text="Sentence")] * 3)
                return {"choices": [{"message": {"content": content}}]}
            if url.endswith("translate"):
                self.assertEqual(params["target_language_code"], "ta-IN")
                return {"translated_text": "தமிழ்"}
            self.assertEqual(params["text"], "தமிழ்")
            self.assertEqual(params["language_code"], "ta-IN")
            return {"audios": ["YQ=="]}
        post.side_effect = respond
        r = self.client.post("/videos", data=self.data, files=self.upload)
        self.assertEqual(r.status_code, 202)
        status = self.client.get(r.json()["status"]).json()
        self.assertEqual(status["stage"], "ready")
        self.assertEqual(status["scenes"][0]["title"], "தமிழ்")
        self.assertEqual(post.call_count, 10)
        render.assert_called_once()

    def test_failed_upload(self):
        r = self.client.post("/videos", data=dict(mode="preview", language="en-IN"), files=self.upload)
        self.assertEqual(self.client.get(r.json()["status"]).json()["stage"], "failed")
        self.assertEqual(self.client.get(r.json()["status"] + "/file").status_code, 409)

    def test_single_key_from_file(self):
        config = self.root / ".env"
        with patch.object(api.agent, "ENV_FILE", config), patch.dict("os.environ", {}, clear=True):
            self.assertFalse(self.client.get("/options").json()["live"])
            config.write_text("SARVAM_API_KEY=local-test-key\n")
            options = self.client.get("/options")
            self.assertTrue(options.json()["live"])
            self.assertNotIn("local-test-key", options.text)
            with patch.dict("os.environ", SARVAM_API_KEY="override"):
                self.assertEqual(api.agent.api_key(), "override")
