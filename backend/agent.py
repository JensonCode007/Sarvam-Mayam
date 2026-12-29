"""Provider calls for the paper explanation, translation and narration."""
import base64
import logging
import os
import re
import subprocess
import sys
import time
from typing import Literal

import requests
from pydantic import BaseModel, Field, ValidationError

from .config import setting

LANGUAGES = dict(zip("en-IN hi-IN ta-IN te-IN ml-IN kn-IN bn-IN gu-IN mr-IN pa-IN od-IN".split(),
                     "English Hindi Tamil Telugu Malayalam Kannada Bengali Gujarati Marathi Punjabi Odia".split()))

# Bulbul v4 voices recorded for each language, narration styles where the catalog has one.
VOICES = {
    "en-IN": "aparna_en_edtech", "hi-IN": "anand_hi_documentary", "ta-IN": "meenakshi_ta_narration",
    "te-IN": "lavanya_te_narration", "ml-IN": "anagha_ml_companion", "kn-IN": "chaitra_kn_narration",
    "bn-IN": "roopa_bn_conversational", "gu-IN": "pooja_gu_conversational",
    "mr-IN": "neha_mr_narration", "pa-IN": "harpreet_pa_narration", "od-IN": "debasish_or_narration",
}

# About 40,000 tokens of the 128,000 token window. Dense papers use more tokens per character.
HEAD, TAIL = 110_000, 50_000
REFERENCES = re.compile(r"^[ \t]*(?:\d+\.?[ \t]*)?(?:references|bibliography)[ \t]*$", re.I | re.M)

PROMPT = """You write the script for a short narrated video that explains a research paper to a curious
person who has never studied the subject. They are scrolling on a phone. Every line has to earn the next one.

Write 5 or 6 scenes, in this order:
1. Open with the most surprising result, or with a concrete situation where today's way goes wrong. Don't open with
   "This paper" or with the name of the method.
2. Show what people did before and what it costs them.
3. Show the first half of the new idea in action. Use one everyday comparison if it is accurate.
4. Show the second half, following on from scene 3.
5. Prove it with the best measured result, using real numbers from the paper.
6. Be honest about what was not tested or does not work, then say what changes for people.

How to write:
- Spoken English. Sentences of at most 16 words. Two or three sentences a scene, 25 to 45 words in total.
- One idea in each scene. Each scene follows from the one before.
- Say in everyday words what a technical term does before you name it. Name only terms the viewer needs again.
- Concrete over abstract: give the before and after numbers instead of saying that something improves a lot.
- Compare like with like: the same task, the same measure, the same model size.
- Only say that something was not tested if the paper says so.
- Write numbers as digits, exactly as the paper gives them. Never invent, combine or estimate one.
- Don't use: novel, leverage, on-par, state-of-the-art, paradigm, prohibitive, various, significantly.

For every scene give:
- title: 3 to 7 words that say what happens in the scene, with a verb.
  Never a section name such as "The Problem", "The Method", "Results" or "Limitations".
- text: the narration.
- quote: one sentence copied from the paper, word for word, that supports the narration. At least 6 words, no "...".
- visual: what the picture shows, with its kind:
  - steps: a process or architecture, 2 to 5 items in order.
  - bars: 2 to 5 measured results on one scale, each written as: name = number. Copy each number exactly as printed
    in the paper. Put the metric or unit in unit, not in the items.
  - compare: two approaches side by side, each item written as: approach: what is true of it.
    Use exactly two approaches with 1 to 3 items each.
  - points: 2 to 4 short phrases.
  - quote: shows the quoted sentence on the page. Leave items empty.
  Items have at most 40 characters. main is the item that matters most, copied exactly.
Vary the kinds. Leave unit and main empty when they do not apply.

Return only JSON in this shape:
{"scenes": [{"title": "", "text": "", "quote": "", "visual": {"kind": "", "items": ["", ""], "main": "", "unit": ""}}]}"""

PLAIN = re.compile(r"(the |key |main )*(problem|challenge|motivation|background|introduction|idea|method|approach|"
                   r"solution|architecture|findings?|results?|evidence|limitations?|conclusions?|impact|future work)"
                   # Words from the outline in the prompt.
                   r"|(the hook|why the obvious|how the idea works|the strongest evidence|what still)\b.*",
                   re.IGNORECASE)

# The prompt must show this same shape. Without it, Sarvam 105B often printed blank space until it ran out of tokens.
VISUAL = {"type": "object", "additionalProperties": False, "required": ["kind", "items", "main", "unit"],
          "properties": {"kind": {"type": "string", "enum": ["steps", "bars", "compare", "points", "quote"]},
                         "items": {"type": "array", "items": {"type": "string"}},
                         "main": {"type": "string"}, "unit": {"type": "string"}}}
SCENE = {"type": "object", "additionalProperties": False, "required": ["title", "text", "quote", "visual"],
         "properties": {"title": {"type": "string"}, "text": {"type": "string"},
                        "quote": {"type": "string"}, "visual": VISUAL}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["scenes"],
          "properties": {"scenes": {"type": "array", "items": SCENE}}}


class Item(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    value: float | None = None
    group: str = Field("", max_length=40)
    focus: bool = False


class Visual(BaseModel):
    kind: Literal["steps", "bars", "compare", "points", "quote"]
    items: list[Item] = Field(default_factory=list, max_length=6)
    unit: str = Field("", max_length=20)


class Scene(BaseModel):
    title: str = Field(min_length=1, max_length=70)
    text: str = Field(min_length=1, max_length=400)
    quote: str = ""
    visual: dict = Field(default_factory=dict)


class Script(BaseModel):
    scenes: list[Scene] = Field(min_length=3, max_length=8)


class VideoError(Exception):
    """A failure with a message that is safe to show."""


def api_key():
    return setting("SARVAM_API_KEY")


def configured():
    return bool(api_key())


def post(url, headers, **params):
    for wait in (2, 8, 20, 35, None):
        response = requests.post(url, headers=headers, json=params, timeout=(10, 150))
        if response.status_code not in (429, 503) or wait is None:
            break
        time.sleep(wait)
    if response.status_code >= 400:
        logging.error("Sarvam returned %s: %s", response.status_code, response.text[:300])
    reason = {401: "Sarvam rejected the API key", 403: "Sarvam rejected the API key",
              402: "The Sarvam account is out of credits", 429: "Sarvam rate limit reached. Try again in a minute",
              503: "Sarvam is overloaded. Try again in a minute"}.get(response.status_code)
    if reason:
        raise VideoError(reason)
    response.raise_for_status()
    return response.json()


def sarvam(route, **params):
    return post("https://api.sarvam.ai/" + route,
                {"api-subscription-key": api_key()}, **params)


def excerpt(text):
    """Drop the reference list, then keep the start and end of very long papers."""
    marks = [m.start() for m in REFERENCES.finditer(text) if m.start() > len(text) * .3]
    if marks:
        text = text[:marks[-1]]
    return text if len(text) <= HEAD + TAIL else text[:HEAD] + "\n[...]\n" + text[-TAIL:]


def preview(text):
    """Two sentences from the abstract, without an external service."""
    body = re.split(r"\babstract\b", text, maxsplit=1, flags=re.I)[-1]
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", " ".join(body.split())) if s][:2]
    return [dict(title=f"Paper excerpt {i}", quote=s, visual={"kind": "quote"},
                 text=s if len(s) <= 200 else s[:200].rsplit(" ", 1)[0] + "…")
            for i, s in enumerate(sentences, 1)]


def picture(visual):
    """Turn the model's lines into items with a label, value, group and focus."""
    items, kind = [], visual.get("kind")
    for line in visual.get("items", []):
        label, value, group = line.strip(), None, ""
        if kind == "compare" and ":" in label:
            group, label = map(str.strip, label.split(":", 1))
        if kind == "bars" and "=" in label:
            label, number = map(str.strip, label.rsplit("=", 1))
            # Anything but one number and a unit, such as 2.3 x 10^19, can't be drawn to scale.
            if found := re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)[^\d·×^]*", number):
                value = float(found[1].replace(",", ""))
        items.append(dict(label=label, value=value, group=group, focus=line.strip() == visual.get("main", "").strip()))
    return dict(kind=kind, unit=visual.get("unit", ""), items=items)


def loose_numbers(scene, evidence):
    """Numbers in the narration or on the picture that the paper does not contain."""
    labels = [i["label"] + " " + i["group"] for i in scene["visual"].get("items", [])]
    return evidence.unknown("\n".join([scene["text"], *labels]))


def doubts(scenes, evidence):
    """Problems that the model can fix: section names as titles, inexact quotes and numbers not in the paper."""
    for n, scene in enumerate(scenes, 1):
        if PLAIN.fullmatch(scene["title"].strip()):
            yield f"scene {n}: the title only names the section. Say what happens in the scene"
        if not evidence.locate(scene["quote"]):
            yield f"scene {n}: the quote is not in the paper word for word. Copy a full sentence exactly"
        if loose := loose_numbers(scene, evidence):
            yield f"scene {n}: the paper does not contain {', '.join(loose)}. Use a number it contains, or none"


def write(text, instruction, evidence):
    messages = [dict(role="system", content=PROMPT),
                dict(role="user", content=f"Focus: {instruction or 'none given'}\nPaper:\n{excerpt(text)}")]
    draft = None
    for _ in range(3):
        # Reasoning counts towards max_tokens. 4096 is the ceiling on the entry plan.
        choice = sarvam("v2/chat/completions", model="sarvam-105b", reasoning_effort="low", temperature=.2,
                        max_tokens=4096, messages=messages,
                        response_format=dict(type="json_schema", json_schema=dict(
                            name="scenes", strict=True, schema=SCHEMA)))["choices"][0]
        content = (choice["message"].get("content") or "").strip()
        try:
            scenes = Script.model_validate_json(content).model_dump()["scenes"]
            for scene in scenes:
                scene["visual"] = picture(scene["visual"])
        except (ValidationError, KeyError, TypeError, AttributeError) as exc:
            where = [(e["loc"], e["type"]) for e in exc.errors()[:3]] if isinstance(exc, ValidationError) else exc
            logging.warning("Unusable script (%s): %s", choice.get("finish_reason"), where)
            continue  # A script that was cut off is not worth showing to the model. Start again.
        problems = list(doubts(scenes, evidence))
        if draft is None or len(problems) < len(draft[1]):
            draft = scenes, problems
        if not problems or len(messages) > 2:
            break
        messages += [dict(role="assistant", content=content),
                     dict(role="user", content="Fix these problems and return the whole script: " + "; ".join(problems))]
    if not draft:
        raise VideoError("The model did not return a usable script. Try again")
    return draft[0]


def check(scene, evidence):
    """Attach the page the quote came from and replace pictures the paper does not support."""
    source = evidence.locate(scene["quote"])
    try:
        visual = Visual(**scene["visual"])
    except (ValidationError, TypeError):
        visual = Visual(kind="quote")
    # A wrong number in the picture is worse than a missing line.
    items = visual.items = [i for i in visual.items if not evidence.unknown(f"{i.label} {i.group}")]
    groups = list(dict.fromkeys(i.group for i in items))
    values = [i.value for i in items]
    good = {"steps": len(items) >= 2, "points": len(items) >= 1, "quote": bool(source),
            "compare": len(groups) == 2 and all(groups),
            "bars": len(items) >= 2 and all(v is not None and v >= 0 for v in values)
            and any(values) and evidence.supports(values)}
    if not good[visual.kind]:
        if source:
            visual = Visual(kind="quote")
        else:
            visual = Visual(kind="points", items=[] if visual.kind == "bars" else items)
    return dict(title=scene["title"], text=scene["text"], visual=visual.model_dump(), source=source,
                unknown=evidence.unknown(scene["text"]))


def script(text, mode, instruction, evidence):
    scenes = preview(text) if mode == "preview" else write(text, instruction, evidence)
    return [check(s, evidence) for s in scenes]


def translate(scene, language):
    done = {}

    def convert(value):
        if value not in done:
            done[value] = value if not re.search(r"[^\W\d_]", value) else sarvam(
                "translate", model="mayura:v1", input=value, source_language_code="en-IN",
                target_language_code=language)["translated_text"]
        return done[value]

    visual = scene["visual"]
    items = [dict(i, label=convert(i["label"]), group=convert(i["group"])) for i in visual["items"]]
    return dict(scene, title=convert(scene["title"]), text=convert(scene["text"]),
                visual=dict(visual, items=items))


def speak(path, text, language, mode):
    # Write to one side first so a restart never picks up half a file.
    part = path.with_suffix(".part.wav")
    if mode != "preview":
        audio = sarvam("text-to-speech", model="bulbul:v4-flash", text=text, language_code=language,
                       speaker=VOICES[language], enable_preprocessing=True, output_audio_codec="wav")
        part.write_bytes(base64.b64decode(audio["audios"][0], validate=True))
    elif sys.platform == "darwin":
        subprocess.run(["say", "-o", str(part), "--data-format=LEI16@22050", "-f", "-"],
                       input=text, encoding="utf8", check=True, timeout=60)
    elif os.name != "nt":
        subprocess.run(["espeak-ng", "-v", "en", "-w", str(part), "--stdin"],
                       input=text, encoding="utf8", check=True, timeout=60)
    else:
        command = """Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SetOutputToWaveFile($env:OUTPUT_WAV)
$s.Speak($env:NARRATION)
$s.Dispose()"""
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                       env={**os.environ, "OUTPUT_WAV": str(part), "NARRATION": text},
                       check=True, timeout=60)
    part.replace(path)
