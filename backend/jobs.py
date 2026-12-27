"""One local job at a time. Each job owns its files and status."""
import json
import logging
from threading import Lock

from . import agent, papers, render

worker = Lock()
status_lock = Lock()


def run(folder, mode, language, instruction, paper):
    def update(stage, **kwargs):
        temp = folder / "status.tmp"
        temp.write_text(json.dumps(dict(stage=stage, mode=mode, language=language, **kwargs)),
                        encoding="utf8")
        with status_lock:
            temp.replace(folder / "status.json")

    with worker:
        try:
            update("extract")
            blocks = paper["blocks"] if paper else papers.extract((folder / "input.pdf").read_bytes(), "pdf")
            text = "\n".join(b["text"] for b in blocks).strip()
            if not text:
                update("failed", error="No text found. Scanned PDFs need OCR.")
                return
            update("explain")
            scenes = agent.script(text, mode, instruction)
            if language != "en-IN":
                update("translate")
                scenes = [agent.translate(s, language) for s in scenes]
            update("narrate")
            for i, scene in enumerate(scenes):
                agent.speak(folder / f"{i}.wav", scene["text"], language, mode)
            render.render(folder, scenes, language, update)
            update("ready", scenes=scenes, video=f"/videos/{folder.name}/file")
        except Exception as exc:
            stage = json.loads((folder / "status.json").read_text())["stage"]
            logging.error("Video %s failed during %s (%s)", folder.name, stage, type(exc).__name__)
            update("failed", error=f"{stage} failed ({type(exc).__name__})")
