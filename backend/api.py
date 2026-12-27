"""Local, single-worker API for the paper library."""
import json
from uuid import uuid4, UUID
import os
import re
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import BackgroundTasks, Form, UploadFile, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from . import agent, jobs, papers

app = FastAPI(title="Sarvam Mayam Paper Library")
ROOT = Path(os.getenv("SARVAM_PAPERS_DIR", Path.home() / "SarvamPapers"))
Source = Literal["arxiv", "europepmc"]
IMPORT_LOCK = Lock()
KEY = re.compile(r"arxiv-" + papers.ARXIV_ID.replace("/", "_") + r"|europepmc-PMC[0-9]+")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source
    id: str = Field(min_length=1, max_length=100)


def lookup(source, query, limit):
    search = papers.arxiv if source == "arxiv" else papers.europe
    try:
        return list(search(query, limit))
    except (papers.requests.RequestException, papers.ET.ParseError, ValueError, KeyError) as exc:
        raise HTTPException(502, "Paper provider search failed") from exc


def read(key):
    if not KEY.fullmatch(key):
        raise HTTPException(404, "Unknown paper")
    try:
        return json.loads((ROOT / key / "paper.json").read_text(encoding="utf8"))
    except FileNotFoundError:
        raise HTTPException(404, "Paper not in library") from None


@app.get("/search")
def search(q: str = Query(min_length=1, max_length=300), source: Source = "arxiv",
           limit: int = Query(5, ge=1, le=10)):
    """Preview metadata. Select a result by sending its source and id to POST /papers."""
    if not q.strip():
        raise HTTPException(422, "Enter a search term")
    return lookup(source, q.strip(), limit)


@app.post("/papers", status_code=201, responses={200: {"description": "Already saved"}})
def import_paper(selection: Selection, response: Response):
    """Resolve a selected ID, extract the full text and return its library key."""
    source, uid = selection.source, selection.id
    pattern = papers.ARXIV_ID if source == "arxiv" else r"PMC[0-9]+"
    if not re.fullmatch(pattern, uid):
        raise HTTPException(422, "Invalid ID for source")
    with IMPORT_LOCK:
        key = papers.storage_key(source, uid)
        if (ROOT / key / "paper.json").is_file():
            response.status_code = 200
            return {"key": key, "cached": True}

        matches = lookup(source, uid, 1)
        expected = re.escape(uid)
        if source == "arxiv" and not re.search(r"v[0-9]+$", uid):
            expected += r"(?:v[0-9]+)?"
        if not matches or not re.fullmatch(expected, matches[0]["id"]):
            raise HTTPException(404, "Provider did not return the requested paper")
        paper = matches[0]
        key = papers.storage_key(source, paper["id"])
        if (ROOT / key / "paper.json").is_file():
            response.status_code = 200
            return {"key": key, "cached": True}
        try:
            papers.save(paper, ROOT)
        except papers.requests.RequestException as exc:
            raise HTTPException(502, "Document download failed") from exc
        except (ValueError, papers.ET.ParseError, papers.PyPdfError) as exc:
            raise HTTPException(422, "Could not extract readable text") from exc
        response.headers["Location"] = f"/papers/{key}"
        return {"key": key, "cached": False}


@app.get("/papers")
def library():
    """Return saved metadata without full text."""
    results = []
    for path in sorted(ROOT.glob("*/paper.json")):
        key = path.parent.name
        if KEY.fullmatch(key):
            paper = read(key)
            paper.pop("blocks", None)
            results.append(dict(paper, key=key))
    return results


@app.get("/papers/{key}")
def document(key: str):
    """Return metadata and extracted text blocks."""
    return read(key)


@app.get("/papers/{key}/source")
def original(key: str):
    """Download the saved original."""
    fmt = "pdf" if key.startswith("arxiv-") else "xml"
    if not KEY.fullmatch(key) or not (ROOT / key / "paper.json").is_file():
        raise HTTPException(404, "Unknown paper")
    path = ROOT / key / f"source.{fmt}"
    if not path.is_file():
        raise HTTPException(404, "Original unavailable")
    return FileResponse(path, filename=f"{key}.{fmt}")


@app.get("/", include_in_schema=False)
def tester():
    return FileResponse(Path(__file__).resolve().parents[1] / "local_ui/index.html")


@app.get("/options")
def options():
    return {"languages": agent.LANGUAGES, "live": agent.configured()}


@app.post("/videos", status_code=202)
def create_video(background: BackgroundTasks, mode: Literal["preview", "live"] = Form(),
                 language: str = Form(), instruction: str = Form("", max_length=600),
                 file: UploadFile | None = None, key: str | None = Form(None)):
    """Submit exactly one PDF or saved library key."""
    if bool(file) == bool(key):
        raise HTTPException(422, "Choose one PDF or one library paper")
    if language not in agent.LANGUAGES or (mode == "preview" and language != "en-IN"):
        raise HTTPException(422, "Unsupported language for this mode")
    if mode == "live" and not agent.configured():
        raise HTTPException(503, "Set SARVAM_API_KEY, NEBIUS_API_KEY and DEEPSEEK_MODEL")
    paper = read(key) if key else None
    if file:
        data = file.file.read(papers.LIMIT + 1)
        if len(data) > papers.LIMIT:
            raise HTTPException(413, "Maximum upload is 50 MiB")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "Expected a PDF")
    uid = uuid4().hex
    folder = ROOT / "videos" / uid
    folder.mkdir(parents=True)
    if file:
        (folder / "input.pdf").write_bytes(data)
    (folder / "status.json").write_text('{"stage":"queued"}')
    background.add_task(jobs.run, folder, mode, language, instruction, paper)
    return {"id": uid, "status": f"/videos/{uid}"}


@app.get("/videos/{uid}")
def status(uid: UUID):
    path = ROOT / "videos" / uid.hex / "status.json"
    if not path.exists():
        raise HTTPException(404, "Unknown video")
    with jobs.status_lock:
        return json.loads(path.read_text(encoding="utf8"))


@app.get("/videos/{uid}/file")
def video(uid: UUID):
    if status(uid)["stage"] != "ready":
        raise HTTPException(409, "Video is not ready")
    return FileResponse(ROOT / "videos" / uid.hex / "video.mp4", media_type="video/mp4")
