"""Small-batch research paper importer."""
import argparse
import json
import re
import sys
import time
from threading import Lock
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from pypdf import PdfReader
from pypdf.errors import PyPdfError

PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
ARXIV = "https://export.arxiv.org/api/query"
LIMIT = 50 * 1024 * 1024


ARXIV_ID = r"(?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z][a-zA-Z.-]*/[0-9]{7})(?:v[0-9]+)?"
_arxiv_lock = Lock()
_next_request = 0.0


def get(url, **params):
    try:
        return _request(url, **params)
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code not in (500, 502, 503, 504):
            raise
    except (requests.Timeout, requests.ConnectionError):
        pass
    time.sleep(1)
    return _request(url, **params)


def _request(url, **params):
    global _next_request
    if url != ARXIV and not url.startswith("https://arxiv.org/"):
        return _download(url, **params)
    with _arxiv_lock:
        time.sleep(max(0, _next_request - time.monotonic()))
        try:
            return _download(url, **params)
        finally:
            _next_request = time.monotonic() + 3


def _download(url, **params):
    headers = {"User-Agent": "SarvamMayam/0.1 (+https://github.com/JensonCode007/Sarvam-Mayam)"}
    with requests.get(url, params=params, headers=headers, timeout=(10, 60), stream=True) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(65536):
            if len(data) + len(chunk) > LIMIT:
                raise ValueError("Response exceeds 50 MiB")
            data.extend(chunk)
        return bytes(data)


def arxiv(query, count):
    match = re.fullmatch(r"(?i)(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|arxiv:)?"
                         rf"({ARXIV_ID})(?:\.pdf)?", query)
    params = ({"id_list": match[1]} if match else
              {"search_query": f"all:{query}", "max_results": count})
    feed = ET.fromstring(get(ARXIV, **params))
    for entry in feed.findall("{*}entry"):
        uid = entry.findtext("{*}id", "").split("/abs/")[-1]
        if not re.fullmatch(ARXIV_ID, uid):
            raise ValueError(entry.findtext("{*}summary", "Unexpected arXiv ID"))
        yield dict(source="arxiv", id=uid, url=f"https://arxiv.org/abs/{uid}",
                   download=f"https://arxiv.org/pdf/{uid}", format="pdf",
                   title=" ".join(entry.findtext("{*}title").split()),
                   authors=[a.text for a in entry.findall("{*}author/{*}name")],
                   abstract=entry.findtext("{*}summary", "").strip(),
                   published=entry.findtext("{*}published"), doi=entry.findtext("{*}doi"))


def europe(query, count):
    if re.fullmatch(r"PMC\d+", query, re.I):
        query = "PMCID:" + query.upper()
    data = json.loads(get(PMC + "/search", query=f"({query}) AND OPEN_ACCESS:Y AND IN_PMC:Y",
                          format="json", resultType="core", pageSize=count))
    for item in data["resultList"]["result"]:
        uid = item.get("pmcid", "")
        if re.fullmatch(r"PMC\d+", uid):
            yield dict(source="europepmc", id=uid, url=f"https://europepmc.org/articles/{uid}",
                       download=f"{PMC}/{uid}/fullTextXML", format="xml",
                       title=item["title"], authors=[a["fullName"] for a in
                       item.get("authorList", {}).get("author", []) if a.get("fullName")],
                       abstract=item.get("abstractText", ""), published=item.get("firstPublicationDate"),
                       doi=item.get("doi"), license=item.get("license"))


def extract(raw, fmt):
    if fmt == "pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Expected PDF")
        for i, page in enumerate(PdfReader(BytesIO(raw)).pages, 1):
            yield {"page": i, "text": (page.extract_text() or "").strip()}
    else:
        body = ET.fromstring(raw).find(".//{*}body")
        if body is None:
            raise ValueError("Missing article body")
        for element in body.iter():
            tag = element.tag.split("}")[-1]
            if tag in ("title", "p"):
                yield {"type": tag, "text": " ".join("".join(element.itertext()).split())}


def storage_key(source, uid):
    return source + "-" + uid.replace("/", "_")


def save(paper, output):
    folder = output / storage_key(paper["source"], paper["id"])
    if (folder / "paper.json").is_file():
        return folder
    raw = get(paper["download"])
    blocks = list(extract(raw, paper["format"]))
    if not any(b["text"] and b.get("type") != "title" for b in blocks):
        raise ValueError("No readable text. Scans may need OCR.")
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        (stage / ("source." + paper["format"])).write_bytes(raw)
        (stage / "paper.json").write_text(json.dumps(dict(paper, blocks=blocks),
                                                    ensure_ascii=False, indent=2), encoding="utf8")
        stage.rename(folder)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Keywords, modern arXiv ID/URL or Europe PMC ID")
    parser.add_argument("--source", choices=["arxiv", "europepmc"], default="arxiv")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--preview", action="store_true", help="List matches without downloading")
    parser.add_argument("--output", type=Path, default=Path.home() / "SarvamPapers")
    args = parser.parse_args()
    search = arxiv if args.source == "arxiv" else europe
    errors = (requests.RequestException, ET.ParseError, ValueError, OSError, PyPdfError, KeyError)
    try:
        papers = list(search(args.query.strip(), args.limit))
    except errors as exc:
        parser.exit(1, f"Search failed: {exc}\n")
    if not papers:
        parser.exit(1, "No matching papers.\n")
    failed = False
    for paper in papers:
        print(paper["id"], paper["title"])
        if not args.preview:
            try:
                print(save(paper, args.output))
            except errors as exc:
                failed = True
                print(f"{paper['id']}: {exc}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

