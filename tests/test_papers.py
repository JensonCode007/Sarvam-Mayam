import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import papers


class ImportTests(unittest.TestCase):
    @patch("backend.papers.get")
    def test_versioned_url(self, get):
        get.return_value = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <id>http://arxiv.org/abs/1706.03762v7</id><title>Title</title>
        <author><name>A</name></author></entry></feed>"""
        paper, = papers.arxiv("https://arxiv.org/pdf/1706.03762v7.pdf", 1)
        get.assert_called_once_with(papers.ARXIV, id_list="1706.03762v7")
        self.assertEqual(paper["authors"], ["A"])
        self.assertEqual(paper["download"], "https://arxiv.org/pdf/1706.03762v7")

    @patch("backend.papers.get")
    def test_full_text_and_cache(self, get):
        get.side_effect = [
            json.dumps({"resultList": {"result": [{"pmcid": "PMC1", "title": "CO₂"}]}}),
            b"<article><body><sec><title>Intro</title><p>A <i>test</i>.</p></sec></body></article>"
        ]
        paper, = papers.europe("PMC1", 1)
        with TemporaryDirectory() as root:
            folder = papers.save(paper, Path(root))
            self.assertEqual(papers.save(paper, Path(root)), folder)
            data = json.loads((folder / "paper.json").read_text(encoding="utf8"))
            self.assertEqual(data["blocks"][1]["text"], "A test.")
            self.assertEqual(data["title"], "CO₂")
            self.assertEqual(get.call_count, 2)

    def test_invalid_documents(self):
        for raw, fmt in [(b"<html/>", "pdf"), (b"<article/>", "xml")]:
            with self.assertRaises(ValueError):
                list(papers.extract(raw, fmt))

    @patch("backend.papers.time.sleep")
    @patch("backend.papers._request")
    def test_transient_failure(self, request, sleep):
        request.side_effect = [papers.requests.Timeout(), b"ok"]
        self.assertEqual(papers.get(papers.PMC), b"ok")
        self.assertEqual(request.call_count, 2)
