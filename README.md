
# Sarvam Mayam

Sarvam Mayam is an AI-powered platform that converts research papers into interactive videos using Sarvam AI.

## Local video studio

The production landing page stays at the repository root. Backend work lives in
`backend/` and the disposable studio in `local_ui/`. Automated checks live in `tests/`.

| Module | Responsibility |
|---|---|
| api.py | FastAPI endpoints and upload validation |
| papers.py | Source search, download, extraction and CLI |
| jobs.py | Sequential video jobs and progress |
| agent.py | Sarvam 105B script, Mayura translation and Bulbul narration |
| render.py | Hyperframes scenes and FFmpeg audio muxing |

### Docker quick start

Install Docker with Compose 2.24+ and use Linux containers. From the repository
root run the following command. Preview works without a key.

```sh
docker compose up --build
```

Open http://127.0.0.1:8078/ for the temporary tester or
http://127.0.0.1:8078/docs for the API. Upload a small text PDF, select
Local preview, then play the result and try a chapter. The Linux preview
uses eSpeak NG. The build runs offline tests before the service starts.

To enable paid requests, copy `backend/.env.example` to `backend/.env` if
missing and set `SARVAM_API_KEY`. Run `docker compose up -d --force-recreate`
after changing the file. The key is supplied at runtime and excluded from the
build context. Avoid sharing Compose configuration dumps that contain secrets.

The named volume `library` keeps papers and videos in /data across restarts.
It is separate from the native library. Stop with `docker compose down`.

### Run without Docker

Use Python 3.11+, Node 22.19+ and FFmpeg with ffprobe on PATH. The local
preview uses Windows PowerShell and System.Speech on Windows or espeak-ng on Linux.

```powershell
python -m pip install -r requirements.txt
cd backend
npm ci
npx hyperframes browser ensure
cd ..
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8077
```

Open http://127.0.0.1:8077/ and upload a text PDF or pick an imported paper.
Preview reads up to two short English excerpts with offline speech. Live mode
uses Sarvam 105B for the script, Mayura for translation and Bulbul for narration.
Copy `backend/.env.example` to `backend/.env` if missing, fill in `SARVAM_API_KEY`,
then refresh the studio. A server environment variable takes precedence.
Never put credentials in the browser or static site. Live requests may incur charges.
For long papers only the first 32,000 and last 16,000 characters are sent.
Review generated explanations for accuracy. Live mode uses mayura:v1 for
non-English scenes, then bulbul:v4-flash. Install fonts for the target script.

### Frontend contract

1. GET /options returns language codes and whether credentials are configured.
2. POST /videos as multipart form data with exactly one of file (PDF up to 50 MiB)
   or key (from /papers), plus language, mode (preview or live) and optional
   instruction (live only). A 202 response contains id and status URL.
3. Poll that URL every 1–2 seconds. Stages are queued, extract, explain,
   translate (if needed), narrate, draw, combine, ready or failed. Show error
   on failure. On ready, use video as the player URL and scenes[].start in
   seconds to seek to a chapter. Chapters are implemented by the player.
4. The local service stores input PDFs, scripts, audio, logs and MP4s under
   ~/SarvamPapers/videos/<id> until manually removed. Jobs run in one process
   and do not resume after restart. Use trusted local files only. Keep this
   unauthenticated tester on loopback and outside public deployments.

### Team handoff

* Frontend developers can replace `local_ui/` using the endpoints above.
  The browser should only communicate with the backend.
* The rendering entry point is `backend/render.py` → `render(folder, scenes,
  language, update)`. Each scene has title and text plus a corresponding
  zero-based WAV file. Keep scene start times in seconds and output video.mp4.
  The current implementation displays timed text slides.
* Before public deployment add authentication, per-user access controls,
  request limits, a durable queue, persistent object storage and a retention
  policy. The current worker serializes jobs locally. Cloudflare infrastructure
  is outside this package.

## Why Sarvam Mayam?

Reading and understanding multiple research papers can be tiring and time-consuming. Skimming through papers may save time, but we often miss important information.

Our goal is not to replace reading research papers, as reading is important to understand the depth and details of the research. Instead, we aim to provide a better alternative to skimming and help people who learn better through visuals.

## How It Works

1. Upload a research paper.
2. Extract relevant content and key concepts.
3. Generate audio narration using Sarvam Bulbul V4.
4. Generate video frames using Hyperframes.
5. Combine the audio and visuals into an interactive video.

## Technologies Used

- Sarvam AI
- Sarvam Bulbul V4
- Hyperframes

## Our Goal

To make research papers easier to understand, more accessible, and visually engaging without replacing the importance of reading the original paper.

**Less time skimming, more time understanding.**

## Website

The landing page is a static site at the root of this repository: `index.html`, `styles.css`, `script.js` and `fonts/`. There is no build step and nothing to install.

For local previews serve only the landing page files listed above.
Serving the repository root directly can expose backend/.env.

Deploy it on Vercel: import this repository, set the framework preset to **Other**, leave the build command and output directory empty, and deploy.

The Anek Latin font in `fonts/` is licensed under the SIL Open Font License (`fonts/OFL.txt`).

## Import research papers

Use Python 3.11+ locally. The importer runs separately from the landing page.
Run these commands from the repository root.

```sh
python -m pip install -r requirements.txt
python -m backend.papers "machine learning" --limit 5 --preview
python -m backend.papers 1706.03762v7
python -m backend.papers "https://arxiv.org/abs/1706.03762"
python -m backend.papers --source europepmc "medical imaging" --limit 3 --preview
python -m backend.papers --source europepmc PMC3257301
python -m unittest -v
```

Preview lists IDs and titles. Without preview the importer saves the first match by default.
Use --limit for up to 10 results and --output to override the SarvamPapers directory
in your home folder. Keep downloads outside the public site. Run one importer at
a time and allow three seconds between arXiv searches per the
[arXiv API terms](https://info.arxiv.org/help/api/tou.html).

Each source and ID gets a directory containing the original source.pdf or source.xml
and UTF-8 paper.json. Existing completed IDs skip the document download.
The JSON includes title, authors, abstract, publication date, DOI when available,
source links and ordered blocks. Use blocks[].text for narration and retain the
page number (PDF, starting at 1) or block index (XML title or paragraph) for citations.

[arXiv](https://info.arxiv.org/help/api/user-manual.html) accepts keywords and modern IDs.
[Europe PMC](https://europepmc.org/RestfulWebService) searches open-access PMC articles.
Check each paper's reuse terms before publishing a video. Responses are capped at
50 MiB. PDF reading order and formulas can be imperfect. There is no OCR.

## Local FastAPI backend

Install requirements.txt as above, then run from the repository root.

```sh
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8077
```

Open http://127.0.0.1:8077/docs to try the endpoints. The API uses the same
~/SarvamPapers library as the CLI. Set SARVAM_PAPERS_DIR before startup to
change it. Use one worker and one local instance for rate limiting and writes.
This is a local unauthenticated service. Keep it on loopback.

1. GET /search?q=machine%20learning&source=arxiv&limit=5 previews up to 10 matches.
   Use source=europepmc for Europe PMC.
2. POST /papers with JSON `{"source":"arxiv","id":"1706.03762v7"}` selects one
   result. Wait for extraction. A new import returns 201 and a Location header.
   A cached import returns 200. Both return a key and cached flag.
3. GET /papers lists saved metadata. GET /papers/arxiv-1706.03762v7 returns
   the full paper JSON. Append /source to download the original.

Invalid inputs and unreadable papers return 422, missing papers return 404,
and provider failures return 502. Temporary network failures and selected
server errors are retried once. The static site remains separate.
