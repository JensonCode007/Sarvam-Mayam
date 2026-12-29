"""API for the paper library and videos. Runs as one process."""
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import agent, auth, bucket, jobs, papers
from .config import number, setting
from .store import DONE, Store

HOME = Path(__file__).resolve().parents[1]
ROOT = Path(os.getenv("SARVAM_PAPERS_DIR", Path.home() / "SarvamPapers"))
Source = Literal["arxiv", "europepmc"]
IMPORT_LOCK = Lock()
KEY = re.compile(r"arxiv-" + papers.ARXIV_ID.replace("/", "_") + r"|europepmc-PMC[0-9]+")


@asynccontextmanager
async def lifespan(app):
    # Fail at startup on bad settings instead of on the first request.
    if not auth.users():
        logging.getLogger("uvicorn.error").warning(
            "MAYAM_TOKENS is not set: anyone who can reach this port can use it. Keep it on loopback.")
    for name in ("MAYAM_DAILY_VIDEOS", "MAYAM_ACTIVE_VIDEOS", "MAYAM_RETENTION_DAYS", "MAYAM_FPS"):
        number(name, 1)
    app.state.store = Store(ROOT)
    jobs.adopt(app.state.store, ROOT)
    app.state.store.resume()
    app.state.worker = jobs.Worker(app.state.store, ROOT)
    app.state.worker.start()
    yield
    app.state.worker.stop()
    app.state.store.close()


app = FastAPI(title="Sarvam Mayam", lifespan=lifespan)
app.mount("/fonts", StaticFiles(directory=HOME / "fonts"), name="fonts")
private = APIRouter(dependencies=[Depends(auth.user)])


@app.middleware("http")
async def guard(request: Request, call_next):
    """Refuse writes from other websites, and oversized bodies before reading them."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Requests from other sites are not allowed"}, 403)
        size = request.headers.get("content-length", "0")
        if size.isdigit() and int(size) > papers.LIMIT + 1024 * 1024:
            return JSONResponse({"detail": "Maximum upload is 50 MiB"}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source
    id: str = Field(min_length=1, max_length=100)


class Login(BaseModel):
    key: str = Field(min_length=1, max_length=200)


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


@app.get("/", include_in_schema=False)
def studio():
    return FileResponse(HOME / "local_ui/index.html", headers={"Cache-Control": "no-cache"})


@app.post("/session", status_code=204)
def sign_in(login: Login, request: Request, response: Response):
    """Exchange an access key for a cookie, so the video player can send it too."""
    if not auth.match(login.key.strip()):
        raise HTTPException(401, "That access key is not valid")
    secure = request.url.scheme == "https" or setting("MAYAM_HTTPS") == "1"
    response.set_cookie(auth.COOKIE, login.key.strip(), max_age=30 * 86400, httponly=True,
                        samesite="strict", secure=secure)


@app.delete("/session", status_code=204)
def sign_out(response: Response):
    response.delete_cookie(auth.COOKIE)


@private.get("/options")
def options(name: str = Depends(auth.user)):
    return {"languages": agent.LANGUAGES, "live": agent.configured(), "user": name}


@private.get("/search")
def search(q: str = Query(min_length=1, max_length=300), source: Source = "arxiv",
           limit: int = Query(5, ge=1, le=10)):
    """Preview metadata. Select a result by sending its source and id to POST /papers."""
    if not q.strip():
        raise HTTPException(422, "Enter a search term")
    return lookup(source, q.strip(), limit)


@private.post("/papers", status_code=201, responses={200: {"description": "Already saved"}})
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


@private.get("/papers")
def library():
    """Return saved metadata without full text. The library is shared by all users."""
    results = []
    for path in sorted(ROOT.glob("*/paper.json")):
        key = path.parent.name
        if KEY.fullmatch(key):
            paper = read(key)
            paper.pop("blocks", None)
            results.append(dict(paper, key=key))
    return results


@private.get("/papers/{key}")
def document(key: str):
    """Return metadata and extracted text blocks."""
    return read(key)


@private.get("/papers/{key}/source")
def original(key: str, inline: bool = False):
    """Download the saved original, or open it in the browser with inline=true."""
    fmt = "pdf" if key.startswith("arxiv-") else "xml"
    if not KEY.fullmatch(key) or not (ROOT / key / "paper.json").is_file():
        raise HTTPException(404, "Unknown paper")
    path = ROOT / key / f"source.{fmt}"
    if not path.is_file():
        raise HTTPException(404, "Original unavailable")
    return FileResponse(path, filename=f"{key}.{fmt}",
                        content_disposition_type="inline" if inline and fmt == "pdf" else "attachment")


def check_limits(store, name, mode):
    """Limits protect a shared server, so they only apply once sign-in is on."""
    if name == auth.LOCAL:
        return
    if store.active(name) >= number("MAYAM_ACTIVE_VIDEOS", 3):
        raise HTTPException(429, "Wait for one of your videos to finish", {"Retry-After": "60"})
    recent = store.recent_live(name) if mode != "preview" else []
    if mode != "preview" and len(recent) >= number("MAYAM_DAILY_VIDEOS", 10):
        wait = max(1, int(recent[0] + 86400 - time.time())) if recent else 86400
        raise HTTPException(429, "You have reached the daily limit for live videos", {"Retry-After": str(wait)})


@private.post("/videos", status_code=202)
def create_video(request: Request, mode: Literal["preview", "live", "custom"] = Form(),
                 language: str = Form(), instruction: str = Form("", max_length=600),
                 file: UploadFile | None = None, key: str | None = Form(None),
                 name: str = Depends(auth.user)):
    """Submit exactly one PDF or saved library key."""
    if bool(file) == bool(key):
        raise HTTPException(422, "Choose one PDF or one library paper")
    if language not in agent.LANGUAGES or (mode == "preview" and language != "en-IN"):
        raise HTTPException(422, "Unsupported language for this mode")
    if mode != "preview" and not agent.configured():
        raise HTTPException(503, "Set SARVAM_API_KEY in backend/.env")
    store = request.app.state.store
    check_limits(store, name, mode)
    if key:
        title = read(key)["title"]
    else:
        data = file.file.read(papers.LIMIT + 1)
        if len(data) > papers.LIMIT:
            raise HTTPException(413, "Maximum upload is 50 MiB")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "Expected a PDF")
        title = Path(file.filename or "Uploaded paper").stem
    uid = uuid4().hex
    folder = ROOT / "videos" / uid
    folder.mkdir(parents=True)
    if file:
        (folder / "input.pdf").write_bytes(data)
    store.add(uid, name, mode, language, instruction, key, title[:300])
    request.app.state.worker.wake.set()
    return {"id": uid, "status": f"/videos/{uid}"}


def owned(request: Request, uid: UUID, name: str = Depends(auth.user)):
    job = request.app.state.store.get(uid.hex, name)
    if not job:
        raise HTTPException(404, "Unknown video")
    return job


@private.get("/videos")
def videos(request: Request, name: str = Depends(auth.user)):
    """The signed-in user's videos, newest first."""
    return request.app.state.store.list(name)


@private.get("/videos/{uid}")
def status(job: dict = Depends(owned)):
    result = {k: job[k] for k in ("id", "stage", "mode", "language", "title", "created")}
    if job["stage"] == "failed":
        result["error"] = job["error"]
    if job["stage"] == "ready":
        result.update(scenes=json.loads(job["scenes"] or "[]"), video=f"/videos/{job['id']}/file")
        if job["key"] and job["key"].startswith("europepmc-"):
            result["source"] = f"https://europepmc.org/articles/{job['key'].split('-', 1)[1]}"
        elif job["key"]:
            result["source"] = f"/papers/{job['key']}/source?inline=true"
        elif (ROOT / "videos" / job["id"] / "input.pdf").is_file():
            result["source"] = f"/videos/{job['id']}/source"
    return result


@private.get("/videos/{uid}/file")
def video(save: bool = False, job: dict = Depends(owned)):
    if job["stage"] != "ready":
        raise HTTPException(409, "Video is not ready")
    path = ROOT / "videos" / job["id"] / "video.mp4"
    if not path.is_file() and job["stored"] and bucket.configured():
        # The link outlasts a long viewing session, because the player asks for more of the file as it plays.
        return RedirectResponse(bucket.link("GET", f"/videos/{job['id']}/video.mp4", 6 * 3600, f"{job['title'][:80]}.mp4" if save else ""),
                                307, {"Cache-Control": "no-store"})
    if not path.is_file():
        raise HTTPException(404, "The video file is missing")
    return FileResponse(path, media_type="video/mp4")


@private.get("/videos/{uid}/poster")
def poster(job: dict = Depends(owned)):
    """A still for the feed. Videos made before posters existed return 404."""
    path = ROOT / "videos" / job["id"] / "poster.jpg"
    if job["stage"] != "ready" or not path.is_file():
        raise HTTPException(404, "No poster")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@private.get("/videos/{uid}/source")
def upload(job: dict = Depends(owned)):
    """Open the uploaded PDF. Add #page=4 to the link to jump to a cited page."""
    path = ROOT / "videos" / job["id"] / "input.pdf"
    if not path.is_file():
        raise HTTPException(404, "This video was made from a library paper")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline",
                        filename="paper.pdf")


@private.delete("/videos/{uid}", status_code=204)
def delete(request: Request, job: dict = Depends(owned)):
    """Remove a video with its paper upload, script and audio."""
    if job["stage"] not in DONE:
        raise HTTPException(409, "Wait for this video to finish")
    jobs.remove(request.app.state.store, ROOT, job["id"])
    request.app.state.worker.wake.set()  # So that it also leaves R2 now.


app.include_router(private)
