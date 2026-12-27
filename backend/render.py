"""Render one HTML composition, then mux the narration with FFmpeg."""
import os
import json
import subprocess
from html import escape
from pathlib import Path

CLI = Path(__file__).parent / "node_modules/hyperframes/bin/hyperframes.mjs"


def run(folder, *cmd):
    with (folder / "render.log").open("ab") as log:
        subprocess.run(cmd, cwd=folder, env={**os.environ, "HYPERFRAMES_NO_TELEMETRY":"1"}, check=True, timeout=900, stdout=log, stderr=log)


def render(folder, scenes, language, update):
    clips = []
    start = 0
    audio = []
    for i, scene in enumerate(scenes):
        name = f"{i}.wav"
        duration = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", name], cwd=folder, timeout=30))
        audio.extend(["-i", name])
        scene["start"] = start
        text = escape(scene["text"])
        size = 46 if len(text) < 145 else 34
        clips.append(f"""<section id="s{i}" class="clip" data-start="{start}"
          data-duration="{duration}" data-track-index="0">
          <header>SARVAM MAYAM &nbsp; / &nbsp; {language} <span>0{i+1} &nbsp; / &nbsp; 0{len(scenes)}</span></header>
          <article><h1>{escape(scene['title'])}</h1><div style="font-size:{size}px">{text}</div></article>
          <footer><b style="width:{100*(i+1)/len(scenes)}%"></b></footer></section>""")
        start += duration
    html = f"""<!doctype html><html lang="{language}"><meta charset="utf-8">
    <style>
    body{{margin:0;background:#101930;color:#f6f1e6;font:24px 'Segoe UI',sans-serif}}
    section{{position:absolute;inset:0;background:radial-gradient(circle at 95% 0,#164a54,transparent 54%),#101930;
    display:flex;flex-direction:column;justify-content:space-between;padding:64px 86px}}
    header,h1{{color:#82edcf}} header{{letter-spacing:4px}}span{{float:right}}
    h1{{font-size:52px;margin:0 0 24px;line-height:1.2}}article{{line-height:1.45;overflow-wrap:anywhere}}
    footer{{background:#ffffff25}}b{{display:block;height:7px;background:#82edcf}}
    </style><body><main data-no-timeline data-composition-id="paper" data-start="0" data-duration="{start}"
    data-width="1280" data-height="720" style="position:relative;width:1280px;height:720px">
    {''.join(clips)}</main>
    <script>for(const s of document.querySelectorAll('section')){{
      const a=s.querySelector('article').animate([{{transform:'translateY(24px)',opacity:0}},
      {{transform:'translateY(0)',opacity:1}}],{{delay:1000*Number(s.dataset.start),duration:420,fill:'both'}});
    }}</script></body></html>"""
    (folder / "index.html").write_text(html, encoding="utf8")
    (folder / "scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf8")
    update("draw")
    run(folder, "node", str(CLI), "render", ".", "-o", "frames.mp4", "--workers", "1",
        "--fps", "12", "--quality", "draft")
    update("combine")
    inputs = "".join(f"[{i+1}:a]" for i in range(len(scenes)))
    run(folder, "ffmpeg", "-v", "error", "-i", "frames.mp4", *audio,
        "-filter_complex", inputs + f"concat=n={len(scenes)}:v=0:a=1[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
        "-movflags", "+faststart", "video.mp4")

