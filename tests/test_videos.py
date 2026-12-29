import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend import api, config


class VideoTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(api, "ROOT", self.root))
        self.client = self.enterContext(TestClient(api.app))
        self.upload = {"file": ("paper.pdf", b"%PDF-test")}
        self.data = dict(language="ta-IN", mode="live", instruction="Explain methods")

    def finish(self, response):
        """Wait for the worker thread and return the final status."""
        self.assertEqual(response.status_code, 202)
        for _ in range(500):
            status = self.client.get(response.json()["status"]).json()
            if status["stage"] in ("ready", "failed"):
                return status
            time.sleep(.01)
        self.fail("The video did not finish")

    def test_invalid_requests(self):
        with patch.dict("os.environ", {"SARVAM_API_KEY": ""}):
            self.assertEqual(self.client.post("/videos", data=self.data, files=self.upload).status_code, 503)
        for values in [dict(mode="preview"), dict(key="PMC1"), dict(language="xx")]:
            r = self.client.post("/videos", data=self.data | values, files=self.upload)
            self.assertEqual(r.status_code, 422)

    @patch("backend.jobs.render.render")
    @patch("backend.agent.post")
    @patch("backend.papers.extract", return_value=[{"page": 1, "text": "This example paper has one sentence."}])
    @patch.dict("os.environ", dict(SARVAM_API_KEY="demo"))
    def test_translated_job(self, extract, post, render):
        def respond(url, headers, **params):
            self.assertTrue(url.startswith("https://api.sarvam.ai/"))
            self.assertEqual(headers["api-subscription-key"], "demo")
            if url.endswith("completions"):
                self.assertEqual(url, "https://api.sarvam.ai/v2/chat/completions")
                self.assertEqual(params["model"], "sarvam-105b")
                self.assertGreater(params["max_tokens"], 2048)
                self.assertIn("Explain methods", params["messages"][1]["content"])
                content = json.dumps({"scenes": [dict(title="Test", text="Sentence",
                                                       quote="This example paper has one sentence")] * 3})
                return {"choices": [{"message": {"content": content}}]}
            if url.endswith("translate"):
                self.assertEqual(params["target_language_code"], "ta-IN")
                return {"translated_text": "தமிழ்"}
            self.assertEqual(params["text"], "தமிழ்")
            self.assertEqual(params["language_code"], "ta-IN")
            self.assertIn("_ta_", params["speaker"])
            return {"audios": ["YQ=="]}
        post.side_effect = respond
        r = self.client.post("/videos", data=self.data, files=self.upload)
        status = self.finish(r)
        self.assertEqual(status["stage"], "ready")
        self.assertEqual(status["scenes"][0]["title"], "தமிழ்")
        self.assertEqual(post.call_count, 10)
        render.assert_called_once()

    @patch("backend.jobs.render")
    @patch("backend.jobs.designer.design")
    @patch("backend.agent.speak")
    @patch("backend.agent.write", return_value=[dict(title="T", text="S", quote="", visual={})] * 3)
    @patch("backend.papers.extract", return_value=[{"page": 1, "text": "Example paper"}])
    @patch.dict("os.environ", dict(SARVAM_API_KEY="demo"))
    def test_custom_job_records_the_voice_before_the_agent_starts(self, extract, write, speak, design, render):
        order = []
        speak.side_effect = lambda *a: order.append("voice")
        render.timing.side_effect = lambda *a: order.append("timing")
        design.side_effect = lambda *a: order.append("design")
        render.render.side_effect = lambda *a: order.append("render")
        r = self.client.post("/videos", data=dict(mode="custom", language="en-IN"), files=self.upload)
        self.assertEqual(self.finish(r)["mode"], "custom")
        self.assertEqual(order, ["voice"] * 3 + ["timing", "design", "render"])

    def test_failed_upload(self):
        r = self.client.post("/videos", data=dict(mode="preview", language="en-IN"), files=self.upload)
        self.assertIn("could not be read", self.finish(r)["error"])
        self.assertEqual(self.client.get(r.json()["status"] + "/file").status_code, 409)

    def test_single_key_from_file(self):
        env = self.root / ".env"
        with patch.object(config, "ENV_FILE", env), patch.dict("os.environ", {}, clear=True):
            self.assertFalse(self.client.get("/options").json()["live"])
            env.write_text("SARVAM_API_KEY=local-test-key\n")
            options = self.client.get("/options")
            self.assertTrue(options.json()["live"])
            self.assertNotIn("local-test-key", options.text)
            with patch.dict("os.environ", SARVAM_API_KEY="override"):
                self.assertEqual(api.agent.api_key(), "override")
