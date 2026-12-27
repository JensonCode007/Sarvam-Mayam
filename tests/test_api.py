from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import api


class LibraryTests(TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(api, "ROOT", Path(root)))
        self.client = self.enterContext(TestClient(api.app))
        self.get = self.enterContext(patch("backend.papers.get"))
        self.selection = {"source": "europepmc", "id": "PMC1"}
        self.metadata = b'{"resultList":{"result":[{"pmcid":"PMC1","title":"Test"}]}}'

    def test_library_roundtrip(self):
        xml = b"<article><body><p>Text</p></body></article>"
        self.get.side_effect = [self.metadata, self.metadata, xml]
        preview = self.client.get("/search?q=test&source=europepmc").json()
        self.assertEqual(preview[0]["id"], "PMC1")
        self.assertEqual(self.client.get("/papers").json(), [])
        result = self.client.post("/papers", json=self.selection)
        self.assertEqual(result.status_code, 201)
        url = result.headers["location"]
        self.assertEqual(self.client.get(url).json()["blocks"][0]["text"], "Text")
        self.assertEqual(self.client.get(url + "/source").content, xml)
        self.assertNotIn("blocks", self.client.get("/papers").json()[0])
        cached = self.client.post("/papers", json=self.selection)
        self.assertEqual(cached.status_code, 200)
        self.assertTrue(cached.json()["cached"])
        self.assertEqual(self.get.call_count, 3)

    def test_validation(self):
        for query in ["q= ", "q=test&limit=11", "q=test&source=other"]:
            self.assertEqual(self.client.get("/search?" + query).status_code, 422)
        bad = dict(self.selection, id="../file")
        self.assertEqual(self.client.post("/papers", json=bad).status_code, 422)
        self.assertEqual(self.client.get("/papers/arxiv-1706.03762").status_code, 404)
        self.get.assert_not_called()

    def test_provider_errors(self):
        self.get.side_effect = [self.metadata, api.papers.requests.Timeout(),
                                self.metadata, b"<article/>"]
        for status in [502, 422]:
            self.assertEqual(self.client.post("/papers", json=self.selection).status_code, status)
            self.assertEqual(self.client.get("/papers").json(), [])

    def test_wrong_version(self):
        self.get.return_value = b"""<feed><entry><id>https://arxiv.org/abs/1706.03762v7</id>
        <title>Test</title></entry></feed>"""
        selected = {"source": "arxiv", "id": "1706.03762v1"}
        self.assertEqual(self.client.post("/papers", json=selected).status_code, 404)
        self.get.assert_called_once()
