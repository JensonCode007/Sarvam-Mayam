import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import api, auth, jobs
from backend.store import MAX_ATTEMPTS, Store

ANA, BEN = "a" * 24, "b" * 24
FORM = dict(mode="preview", language="en-IN")
PDF = {"file": ("My paper.pdf", b"%PDF-test")}


class AccessTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(api, "ROOT", self.root))
        self.enterContext(patch.dict("os.environ", MAYAM_TOKENS=f"ana:{ANA}, ben:{BEN}", SARVAM_API_KEY="demo",
                                     MAYAM_ACTIVE_VIDEOS="2", MAYAM_DAILY_VIDEOS="3"))
        # Jobs stay queued so the tests control their stage.
        self.enterContext(patch.object(jobs.Worker, "run"))
        self.client = self.enterContext(TestClient(api.app))
        self.store = api.app.state.store

    def ask(self, method, path, key=ANA, **kwargs):
        return self.client.request(method, path, headers={"Authorization": f"Bearer {key}"}, **kwargs)

    def submit(self, key=ANA, **values):
        return self.ask("POST", "/videos", key, data=FORM | values, files=PDF)

    def test_everything_needs_a_key(self):
        for path in ("/options", "/papers", "/search?q=x", "/videos", "/videos/" + "0" * 32):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(self.ask("GET", path, "c" * 24).status_code, 401, path)
        self.assertEqual(self.client.post("/videos", data=FORM, files=PDF).status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_sign_in_cookie(self):
        self.assertEqual(self.client.post("/session", json={"key": "wrong"}).status_code, 401)
        response = self.client.post("/session", json={"key": BEN})
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("samesite=strict", response.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/options").json()["user"], "ben")
        self.client.delete("/session")
        self.assertEqual(self.client.get("/options").status_code, 401)

    def test_videos_are_private(self):
        path = self.submit().json()["status"]
        self.store.stage(path.split("/")[-1], "ready", scenes=[])
        self.assertEqual(self.ask("GET", path).json()["title"], "My paper")
        self.assertEqual(self.ask("GET", path + "/source").content, b"%PDF-test")
        self.assertEqual(self.ask("GET", path + "/poster").status_code, 404)
        (self.root / "videos" / path.split("/")[-1] / "poster.jpg").write_bytes(b"jpg")
        self.assertEqual(self.ask("GET", path + "/poster").content, b"jpg")
        self.assertEqual(self.ask("GET", "/videos", BEN).json(), [])
        for method, suffix in [("GET", ""), ("GET", "/file"), ("GET", "/source"), ("GET", "/poster"), ("DELETE", "")]:
            self.assertEqual(self.ask(method, path + suffix, BEN).status_code, 404, suffix)
        self.assertEqual(self.ask("DELETE", path).status_code, 204)
        self.assertEqual(self.ask("GET", path).status_code, 404)
        self.assertEqual(list((self.root / "videos").iterdir()), [])

    def test_video_that_is_only_in_the_bucket_is_played_from_there(self):
        uid = self.submit().json()["id"]
        self.store.stage(uid, "ready")
        path = f"/videos/{uid}/file"
        self.assertEqual(self.ask("GET", path).status_code, 404)
        self.store.mark(uid, True)
        with patch.dict("os.environ", R2_URL="https://v.example", R2_SECRET="hidden"):
            made = self.client.get(path, headers={"Authorization": f"Bearer {ANA}"}, follow_redirects=False)
            self.assertEqual(made.status_code, 307)
            self.assertTrue(made.headers["location"].startswith(f"https://v.example/videos/{uid}/video.mp4?"))
            self.assertNotIn("hidden", made.headers["location"])
            self.assertEqual(self.ask("GET", path, BEN).status_code, 404)

    def test_limits(self):
        ids = [self.submit().json()["id"] for _ in range(2)]
        self.assertEqual(self.submit().status_code, 429)
        self.assertEqual(self.submit(BEN).status_code, 202)
        self.assertEqual(self.ask("DELETE", "/videos/" + ids[0]).status_code, 409)
        for uid in ids:
            self.store.stage(uid, "failed")
        for _ in range(3):
            uid = self.submit(mode="live").json()["id"]
            self.store.stage(uid, "failed")
            self.ask("DELETE", "/videos/" + uid)
        blocked = self.submit(mode="live")
        self.assertEqual(blocked.status_code, 429)
        self.assertGreater(int(blocked.headers["retry-after"]), 80000)
        self.assertEqual(self.submit().status_code, 202)

    def test_other_sites_cannot_submit(self):
        for origin, code in [("https://evil.example", 403), ("null", 403), ("http://testserver", 204)]:
            response = self.client.post("/session", json={"key": ANA}, headers={"Origin": origin})
            self.assertEqual(response.status_code, code, origin)
        big = self.client.post("/videos", content=b"", headers={"Content-Length": str(60 * 1024 * 1024)})
        self.assertEqual(big.status_code, 413)

    def test_weak_keys_are_refused(self):
        for value in ("ana:short", "ana", f"ana:{ANA},ana:{BEN}", f"local:{ANA}"):
            with patch.dict("os.environ", MAYAM_TOKENS=value), self.assertRaises(ValueError):
                auth.users()


class QueueTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root)
        self.addCleanup(self.store.close)
        self.worker = jobs.Worker(self.store, self.root)

    def add(self, uid="one", **kwargs):
        (self.root / "videos" / uid).mkdir(parents=True)
        self.store.add(uid, "local", "live", "hi-IN", "", None, "Paper", **kwargs)

    def test_interrupted_jobs_resume(self):
        self.add()
        for _ in range(MAX_ATTEMPTS):
            self.assertEqual(self.store.claim()["id"], "one")
            self.assertIsNone(self.store.claim())
            self.store.resume()
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.get("one", "local")["stage"], "failed")

    @patch("backend.jobs.render.render", side_effect=[OSError, None])
    @patch("backend.agent.sarvam")
    def test_a_second_run_does_not_pay_twice(self, sarvam, render):
        script = json.dumps({"scenes": [dict(title="T", text="S")] * 3})

        def respond(route, **params):
            return {"v2/chat/completions": {"choices": [{"message": {"content": script}}]},
                    "translate": {"translated_text": "नमस्ते"}, "text-to-speech": {"audios": ["YQ=="]}}[route]
        sarvam.side_effect = respond
        self.add()
        (self.root / "videos/one/blocks.json").write_text('[{"page": 1, "text": "Paper"}]')
        self.worker.process(self.store.get("one", "local"))
        self.assertEqual(self.store.get("one", "local")["error"], "narrate failed (OSError)")
        paid = sarvam.call_count
        self.worker.process(self.store.get("one", "local"))
        self.assertEqual(self.store.get("one", "local")["stage"], "ready")
        self.assertEqual(sarvam.call_count, paid)

    def test_retention(self):
        self.add("old", created=time.time() - 8 * 86400, stage="ready")
        self.add("new", stage="ready")
        self.add("busy", created=time.time() - 8 * 86400)
        self.worker.purge()
        self.assertEqual(len(self.store.list("local")), 3)
        with patch.dict("os.environ", MAYAM_RETENTION_DAYS="7"):
            self.worker.purge()
        self.assertEqual({v["id"] for v in self.store.list("local")}, {"new", "busy"})
        self.assertFalse((self.root / "videos/old").exists())

    def test_earlier_videos_are_listed(self):
        folder = self.root / "videos/earlier"
        folder.mkdir(parents=True)
        scenes = [dict(title="A", text="B", start=0)]
        (folder / "status.json").write_text(json.dumps(dict(stage="ready", mode="live", language="ta-IN", scenes=scenes)))
        for _ in range(2):
            jobs.adopt(self.store, self.root)
        video, = self.store.list("local")
        self.assertEqual((video["stage"], video["language"]), ("ready", "ta-IN"))
        self.assertEqual(json.loads(self.store.get("earlier", "local")["scenes"]), scenes)
