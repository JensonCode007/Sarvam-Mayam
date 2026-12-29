from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import patch

import requests

from backend import bucket, jobs
from backend.store import Store

SETTINGS = dict(R2_URL="https://videos.example/", R2_SECRET="hidden")
A = f"/videos/{'a' * 32}/video.mp4"


class LinkTests(TestCase):
    @patch.dict("os.environ", SETTINGS)
    @patch("backend.bucket.time.time", return_value=1800000000)
    def test_signature_covers_everything_the_worker_reads(self, now):
        made = bucket.link("GET", A, 60)
        self.assertTrue(made.startswith(f"https://videos.example{A}?until=1800000060&sign="))
        self.assertNotIn("hidden", made)
        others = [bucket.link("PUT", A, 60), bucket.link("GET", A.replace("a", "b"), 60),
                  bucket.link("GET", A, 61), bucket.link("GET", A, 60, "x.mp4")]
        self.assertEqual(len({link.split("sign=")[1][:64] for link in [made, *others]}), 5)


class SyncTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root)
        self.addCleanup(self.store.close)
        self.worker = jobs.Worker(self.store, self.root)
        self.enterContext(patch.dict("os.environ", SETTINGS | {"R2_KEEP_LOCAL": "1"}))
        self.put = self.enterContext(patch("backend.bucket.requests.put", return_value=Box(status_code=200)))
        self.gone = self.enterContext(patch("backend.bucket.requests.delete", return_value=Box(status_code=204)))
        self.folder = self.root / "videos/one"
        self.folder.mkdir(parents=True)
        for name in ("video.mp4", "poster.jpg", "0.wav", "script.json"):
            (self.folder / name).write_bytes(b"data")
        self.store.add("one", "local", "live", "en-IN", "", None, "Paper", stage="ready")

    def test_finished_video_is_uploaded_once(self):
        self.worker.sync()
        self.worker.sync()
        self.assertEqual(self.put.call_count, 2)
        self.assertIn("https://videos.example/videos/one/video.mp4?", self.put.call_args_list[0].args[0])
        self.assertTrue((self.folder / "video.mp4").is_file())

    def test_local_copy_goes_only_after_upload_and_only_if_asked(self):
        with patch.dict("os.environ", R2_KEEP_LOCAL="0"):
            self.put.side_effect = requests.ConnectionError("https://secret-link")
            with self.assertLogs(level="ERROR") as logs:
                self.worker.sync()
            self.assertNotIn("secret-link", str(logs.output))
            self.assertTrue((self.folder / "video.mp4").is_file())
            self.put.side_effect = None
            self.put.return_value = Box(status_code=403)
            with self.assertLogs(level="ERROR"):
                self.worker.sync()
            self.assertTrue((self.folder / "video.mp4").is_file())
            self.put.return_value = Box(status_code=200)
            self.worker.sync()
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["poster.jpg", "script.json"])

    def test_deleted_video_leaves_the_bucket_even_after_an_error(self):
        self.worker.sync()
        jobs.remove(self.store, self.root, "one")
        self.gone.return_value = Box(status_code=500)
        with self.assertLogs(level="ERROR"):
            self.worker.sync()
        self.gone.return_value = Box(status_code=204)
        self.worker.sync()
        self.worker.sync()
        self.assertEqual(self.gone.call_count, 3)
        self.assertEqual(self.store.unsynced(), [])

    def test_publishing_uses_the_public_name(self):
        with patch("builtins.print"):
            bucket.publish(self.folder, "lora")
        self.assertEqual([call.args[0].split("?")[0] for call in self.put.call_args_list],
                         ["https://videos.example/public/lora.mp4", "https://videos.example/public/lora.jpg"])
        with self.assertRaises(ValueError):
            bucket.publish(self.folder, "../videos")

    def test_nothing_happens_without_settings(self):
        with patch.dict("os.environ", R2_URL=""), patch.object(bucket, "setting", lambda n: ""):
            self.worker.sync()
        self.put.assert_not_called()

    def test_older_database_gets_the_new_column(self):
        self.store.query("ALTER TABLE jobs DROP COLUMN stored")
        again = Store(self.root)
        self.addCleanup(again.close)
        self.assertEqual(again.get("one", "local")["stored"], 0)
