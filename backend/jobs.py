"""One worker thread takes videos from the queue in order."""
import json
import logging
import shutil
from threading import Event, Thread

import requests

from . import agent, bucket, designer, papers, render
from .config import number, setting
from .evidence import Evidence


def saved(path, make):
    """Reuse the result of a paid step when a job runs again after a restart."""
    if path.is_file():
        return json.loads(path.read_text(encoding="utf8"))
    result = make()
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf8")
    temp.replace(path)
    return result


def adopt(store, root):
    """List videos made before the queue had a database. They belong to the local user."""
    for path in root.glob("videos/*/status.json"):
        old = json.loads(path.read_text(encoding="utf8"))
        ready = old["stage"] == "ready"
        store.add(path.parent.name, "local", old.get("mode", "preview"), old.get("language", "en-IN"),
                  "", None, "Earlier video", path.stat().st_mtime, "ready" if ready else "failed",
                  None if ready else old.get("error", "Interrupted"), old.get("scenes"))


def remove(store, root, uid):
    store.delete(uid)
    shutil.rmtree(root / "videos" / uid, ignore_errors=True)


class Worker(Thread):
    def __init__(self, store, root):
        super().__init__(daemon=True, name="videos")
        self.store, self.root = store, root
        self.wake, self.stopping = Event(), Event()

    def run(self):
        while not self.stopping.is_set():
            try:
                self.purge()
                self.sync()
                job = self.store.claim()
                if job:
                    self.process(job)
                    continue
            except Exception:
                if self.stopping.is_set():
                    return
                logging.exception("Video queue error")
            self.wake.wait(60)
            self.wake.clear()

    def stop(self):
        """A video in progress goes back in the queue at the next start."""
        self.stopping.set()
        self.wake.set()
        self.join(timeout=5)

    def purge(self):
        days = number("MAYAM_RETENTION_DAYS", 0)
        for uid in self.store.expired(days) if days else []:
            remove(self.store, self.root, uid)

    def sync(self):
        """Copy finished videos to R2 and remove deleted ones. What fails is tried again on the next pass."""
        if not bucket.configured():
            return
        for job in self.store.unsynced():
            uid, folder = job["id"], self.root / "videos" / job["id"]
            try:
                if job["deleted"]:
                    bucket.delete(uid)
                elif not (folder / "video.mp4").is_file():
                    continue
                else:
                    bucket.save(folder, uid)
            except OSError as exc:  # Includes network errors from requests.
                # Their messages can hold a signed link, so only the type or status is logged.
                logging.error("Video %s could not be synced with R2 (%s)", uid,
                              type(exc).__name__ if isinstance(exc, requests.RequestException) else exc)
                return
            self.store.mark(uid, not job["deleted"])
            if not job["deleted"] and setting("R2_KEEP_LOCAL", "1") == "0":
                for path in [folder / "video.mp4", *folder.glob("*.wav"), *folder.glob("*.clip.mp4")]:
                    path.unlink(missing_ok=True)

    def process(self, job):
        folder = self.root / "videos" / job["id"]
        mode, language = job["mode"], job["language"]
        stage = "extract"

        def update(name):
            nonlocal stage
            stage = name
            self.store.stage(job["id"], name)

        try:
            if job["key"]:
                paper = json.loads((self.root / job["key"] / "paper.json").read_text(encoding="utf8"))
                blocks = paper["blocks"]
            else:
                try:
                    blocks = saved(folder / "blocks.json", lambda: list(
                        papers.extract((folder / "input.pdf").read_bytes(), "pdf")))
                except papers.PyPdfError as exc:
                    raise agent.VideoError("This PDF is damaged or locked and could not be read") from exc
            text = "\n".join(b["text"] for b in blocks).strip()
            if not text:
                raise agent.VideoError("No text found. Scanned PDFs need OCR")
            update("explain")
            scenes = saved(folder / "script.json", lambda: agent.script(
                text, mode, job["instruction"], Evidence(blocks)))
            if language != "en-IN":
                update("translate")
                scenes = [saved(folder / f"{i}.{language}.json", lambda s=s: agent.translate(s, language))
                          for i, s in enumerate(scenes)]
            update("narrate")
            for i, scene in enumerate(scenes):
                path = folder / f"{i}.wav"
                if not path.is_file():
                    agent.speak(path, scene["text"], language, mode)
            if mode == "custom":
                update("design")
                render.timing(folder, scenes)
                designer.design(self.root, folder, scenes, agent.LANGUAGES[language], job["title"],
                                agent.api_key())
            render.render(folder, scenes, language, update, job["title"])
            self.store.stage(job["id"], "ready", scenes=scenes)
        except Exception as exc:
            if self.stopping.is_set():
                return
            logging.error("Video %s failed during %s (%s)", job["id"], stage, type(exc).__name__)
            self.store.stage(job["id"], "failed", error=str(exc) if isinstance(exc, agent.VideoError)
                             else f"{stage} failed ({type(exc).__name__})")
