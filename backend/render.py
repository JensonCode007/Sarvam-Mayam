"""Render one HTML composition, then mux the narration with FFmpeg."""
import os
import re
import shutil
import subprocess
from html import escape
from pathlib import Path

from . import visuals
from .config import number

HERE = Path(__file__).parent
CLI = HERE / "node_modules/hyperframes/bin/hyperframes.mjs"
FONT = HERE.parent / "fonts/anek-latin.woff2"
# Silence around each narration clip, in seconds.
LEAD, TAIL = .25, .45
# Where a custom picture goes in the 1080 by 1920 frame: under the title, above the caption.
CLIP_TOP = 375


def run(folder, *cmd):
    with (folder / "render.log").open("ab") as log:
        subprocess.run(cmd, cwd=folder, env={**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1"},
                       check=True, timeout=1800, stdout=log, stderr=log)


def length(folder, name):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", name], cwd=folder, timeout=30))


def pauses(folder, name):
    """The seconds at which speech starts again after a short silence."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", name, "-af", "silencedetect=noise=-38dB:d=0.1",
                          "-f", "null", "-"], cwd=folder, capture_output=True, text=True, timeout=60).stderr
    return [float(t) for t in re.findall(r"silence_end: ([\d.]+)", log)]


def timing(folder, scenes):
    """Give each scene its start, duration and caption times from its narration."""
    start = 0
    for i, scene in enumerate(scenes):
        spoken = length(folder, f"{i}.wav")
        scene["start"] = round(start, 3)
        scene["duration"] = round(LEAD + spoken + TAIL, 3)
        scene["cues"] = visuals.cues(scene["text"], start + LEAD, spoken, pauses(folder, f"{i}.wav"))
        start += scene["duration"]


def page(scenes, language, title, total):
    """The composition. Scenes already have start, duration and cues."""
    clips = []
    for i, scene in enumerate(scenes):
        source = scene["source"]
        where = f"Page {source['page']}" if source and source["page"] else ""
        custom = scene.get("custom")
        picture = "" if custom else visuals.picture(scene, scene["start"] + LEAD, scene["duration"] - LEAD - TAIL)
        clips.append(
            f'<section id="s{i}" class="clip{" custom" if custom else ""}" data-start="{scene["start"]}" data-duration="{scene["duration"]}" '
            f'data-track-index="0"><header lang="en"><span>{escape(title)}</span><span>{where}</span></header>'
            f'<h1>{escape(scene["title"])}</h1>'
            f'<div class="stage">{picture}</div>'
            f'{visuals.caption(scene["cues"])}</section>')
    return (f'<!doctype html><html lang="{language}"><head><meta charset="utf-8"><style>{visuals.STYLE}</style></head>'
            f'<body><main data-no-timeline data-composition-id="paper" data-start="0" data-duration="{total}" '
            f'data-width="720" data-height="1280">{"".join(clips)}</main>'
            f'<script>{visuals.SCRIPT}</script></body></html>')


def render(folder, scenes, language, update, title=""):
    """Add start, duration and cues to each scene, then write video.mp4."""
    timing(folder, scenes)
    total = round(scenes[-1]["start"] + scenes[-1]["duration"], 3)
    media, chains, picture = [], [], "0:v"
    for i, scene in enumerate(scenes):
        media.extend(["-i", f"{i}.wav"])
        chains.append(f"[{i + 1}:a]adelay={LEAD * 1000:.0f}:all=1,apad=whole_dur={scene['duration']}[a{i}]")
    # Custom pictures are laid over the page. The last frame holds if a clip is a little short.
    for n, scene in enumerate([s for s in scenes if s.get("custom")]):
        media.extend(["-i", f"{scenes.index(scene)}.clip.mp4"])
        first, last = scene["start"], round(scene["start"] + scene["duration"] - .001, 3)
        chains.append(f"[{len(scenes) + 1 + n}:v]setpts=PTS-STARTPTS+{first}/TB[c{n}]")
        chains.append(f"[{picture}][c{n}]overlay=0:{CLIP_TOP}:enable='between(t,{first},{last})'[v{n}]")
        picture = f"v{n}"
    encode = ["copy"] if picture == "0:v" else ["libx264", "-crf", "18", "-preset", "fast", "-g", "48",
                                                "-pix_fmt", "yuv420p"]
    shutil.copyfile(FONT, folder / FONT.name)
    (folder / "index.html").write_text(page(scenes, language, title, total), encoding="utf8")
    update("draw")
    run(folder, "node", str(CLI), "render", ".", "-o", "frames.mp4", "--workers", "1",
        "--fps", str(number("MAYAM_FPS", 24)), "--quality", "looks", "--keyframe-interval", "2",
        "--resolution", "portrait")
    update("combine")
    joined = "".join(f"[a{i}]" for i in range(len(scenes)))
    run(folder, "ffmpeg", "-y", "-v", "error", "-i", "frames.mp4", *media, "-filter_complex",
        ";".join(chains) + f";{joined}concat=n={len(scenes)}:v=0:a=1[a]",
        "-map", picture if picture == "0:v" else f"[{picture}]", "-map", "[a]", "-c:v", *encode, "-c:a", "aac",
        "-movflags", "+faststart", "video.mp4")
    # A frame near the end of the first scene, when its picture is complete.
    run(folder, "ffmpeg", "-y", "-v", "error", "-ss", str(round(scenes[0]["duration"] * .85, 3)), "-i", "video.mp4",
        "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", "poster.jpg")
    (folder / "frames.mp4").unlink()
