
# Sarvam Mayam

Sarvam Mayam is an AI-powered platform that converts research papers into interactive videos using Sarvam AI.

## Video studio

The landing page stays at the repository root. The backend lives in `backend/`, the
studio page in `local_ui/` and the automated checks in `tests/`.

| Module | Responsibility |
|---|---|
| api.py | FastAPI endpoints, upload validation, limits |
| auth.py | Sign-in with access keys |
| papers.py | Source search, download, extraction and CLI |
| store.py | Video queue and ownership in SQLite |
| bucket.py | Finished videos in Cloudflare R2 |
| jobs.py | Worker thread, resume after a restart, retention |
| agent.py | Sarvam 105B script, Mayura translation and Bulbul narration |
| designer.py | Custom pictures from a Sarvam managed agent. Its instructions are in `scene-skill/` |
| evidence.py | Checks quotes and numbers against the paper |
| visuals.py | HTML for each kind of picture, and captions |
| render.py | Hyperframes rendering and FFmpeg audio muxing |
| config.py | Settings from the environment or `backend/.env` |

### Docker quick start

Install Docker with Compose 2.24+ and use Linux containers. From the repository
root run the following command. Preview works without a key.

```sh
docker compose up --build
```

Open http://127.0.0.1:8078/ for the studio or http://127.0.0.1:8078/docs for the API.
Choose Make, search for a paper or upload a text PDF, and select Quick preview. The video
appears in the feed when it is ready. The build runs offline tests before the service starts.

The studio works like a reels feed. Swipe or use the up and down arrow keys for the next
video, tap to pause, and use the bars at the bottom or the left and right arrow keys to
move between parts. Script opens the transcript with the quoted passages.

To make full explanations, copy `backend/.env.example` to `backend/.env` if
missing and set `SARVAM_API_KEY`. Run `docker compose up -d --force-recreate`
after changing the file. The key is supplied at runtime and excluded from the
build context. Avoid sharing Compose configuration dumps that contain secrets.

The named volume `library` keeps papers and videos in /data across restarts.
It is separate from the native library. Stop with `docker compose down`.

### Run without Docker

Use Python 3.11+, Node 22.19+ and FFmpeg with ffprobe on PATH. The preview voice is
System.Speech on Windows, `say` on macOS and espeak-ng on Linux.

```sh
python -m pip install -r requirements.txt
cd backend
npm ci
npx hyperframes browser ensure
cd ..
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8077
```

Open http://127.0.0.1:8077/. Copy `backend/.env.example` to `backend/.env` if missing,
fill in `SARVAM_API_KEY`, then refresh the studio. A server environment variable takes
precedence. Never put credentials in the browser or static site.
Install fonts for the target script. The Docker image already has them.

### How a video is made

1. **Script.** Sarvam 105B gets the paper without its reference list and returns 5 or 6
   scenes as JSON: a hook, why the obvious way fails, how the idea works, the evidence and
   what is untested. Papers over 160,000 characters are cut to the first 110,000 and last
   50,000. A script that was cut off is requested again. Section names as titles, inexact
   quotes and numbers that are not in the paper are sent back for correction once.
2. **Check.** Each scene comes with a sentence copied from the paper. The backend looks
   that sentence up in the extracted text. If it is there, the scene cites its page.
   If not, the scene has no citation and the studio says so. Numbers in the narration that
   are not in the paper are listed in the script view. A chart is only drawn when
   every value on it is printed somewhere in the paper.
   This does not prove the narration is right, so review it before publishing.
3. **Translate and narrate.** Mayura translates titles, narration and labels. Quotes stay
   in the paper's language. Bulbul v4 reads each scene with a voice for that language,
   set in `VOICES` in `agent.py`.
4. **Draw.** Videos are vertical, 1080 by 1920. A scene shows steps, bars, a comparison,
   short points or the quoted passage. The bottom fifth of the frame stays empty because
   players put their controls there. Caption timing is estimated from the length of the text,
   then moved to the nearest pause in the voice.
5. **Combine.** FFmpeg joins the frames and narration into `video.mp4`.

Preview skips the AI: it reads two excerpts in English and highlights them on the page.

**Custom animation** (mode `custom`) adds a step between the voice and drawing. For each scene, a
[Sarvam managed agent](https://docs.sarvam.ai/managed-agents/overview) gets the narration with its
real timing, the content and the quoted passage. It writes a new animation, renders it with
Hyperframes in Sarvam's sandbox, looks at the frames and fixes them. All scenes are designed at the
same time. The app adds the title, captions and voice, so those look the same in every video.

- The first custom video creates an agent called `mayam-designer` and a skill called `paper-scene`
  on your Sarvam account. They are replaced when the files in `scene-skill/` change. Their IDs are
  in `designer.json` in the library folder. Sessions are deleted once their clip is saved.
- A scene uses the built-in picture if its clip is missing, has the wrong size or length, or shows
  a number the agent was not given. The studio says how many scenes that happened to. Numbers
  drawn by script are not checked, so review the video before publishing.
- A clip that fails these checks, or stands still for over 2 seconds, goes back to the agent once.
- Each scene is stopped after 12 minutes, and its last render is used.
- One measured run: a 4-scene, 82-second video took 8 minutes and about 12 rupees of agent tokens.
  Token counts for each scene are in `{scene}.usage.json` next to the video.

Live requests use Sarvam credits. A translated video takes one script request, one
narration request per scene and one translation request per title, narration and label.
Rate limits (429) and overload (503) are retried with a growing delay.

### Frontend contract

Every endpoint except `/` and `/session` needs sign-in when `MAYAM_TOKENS` is set.

1. GET /options returns language codes, whether credentials are configured and the user.
2. POST /videos as multipart form data with exactly one of file (PDF up to 50 MiB)
   or key (from /papers), plus language, mode (preview, live or custom) and
   optional instruction (not for preview). A 202 response contains id and status URL. 429 means a
   limit was reached and has a Retry-After header.
3. Poll that URL every 1–2 seconds. Stages are queued, extract, explain,
   translate (if needed), narrate, design (custom only), draw, combine, ready or failed. Show error
   on failure.
4. On ready, use video as the player URL. Each item in scenes has title, text, start
   and duration in seconds, cues (caption lines with start and end) and source (page,
   quote and the text around it, or null) and unknown (numbers that are not in the paper). In custom mode, custom says whether the scene has
   its own animation. The top-level source is a link to the paper.
   Add `#page=N` to it for PDFs. Videos made before this version only have title, text
   and start.
   GET /videos/{id}/poster returns a still image, or 404 for older videos.
5. GET /videos lists the user's videos. DELETE /videos/{id} removes a finished one with
   its upload, script and audio.

Writes from another origin are refused, so serve the frontend from the same host. A proxy
in front of the server must pass the original Host header.

### Credentials

`backend/.env.example` is the template with every setting, where each one comes from and which
are secret. The filled-in `backend/.env` is ignored by Git and Docker. Never commit it.

| Secret | Where it comes from |
|---|---|
| SARVAM_API_KEY | The Sarvam dashboard |
| MAYAM_TOKENS | You make it. One key for each person who uses the studio |
| R2_SECRET | You make it. The same value as `LINK_SECRET` in the Cloudflare Worker |

To add them in Vercel, open the project, then Settings, Environment Variables, and choose
Import .env with a filled-in copy of the template. Variables apply to the next deployment.

The landing page on Vercel needs none of these: it is static and its videos are public. They are
only for the studio server, which can't run on Vercel as it is now. It keeps one worker running for
minutes at a time, and needs a disk for its queue plus Chrome and FFmpeg. Use a host that runs the
Docker image with a persistent volume at `/data`.

### Settings

Set these in the environment or `backend/.env`. See `backend/.env.example`.

| Name | Meaning |
|---|---|
| SARVAM_API_KEY | Needed for full explanations |
| MAYAM_TOKENS | `name:key` pairs separated by commas. Turns sign-in on |
| MAYAM_HTTPS | Set to 1 behind an HTTPS proxy so the cookie is marked secure |
| MAYAM_DAILY_VIDEOS | Videos that use Sarvam, per person in 24 hours, default 10. Needs sign-in |
| MAYAM_ACTIVE_VIDEOS | Unfinished videos per person, default 3. Needs sign-in |
| MAYAM_RETENTION_DAYS | Delete videos after this many days, default 0 (keep) |
| MAYAM_FPS | Frames per second, default 24 |
| R2_URL, R2_SECRET | Copy finished videos to R2 through the Worker at this address |
| R2_KEEP_LOCAL | Set to 0 to remove the video and its audio from this disk once R2 has the video. Default 1 |

### Storing videos in Cloudflare R2

The Worker in `cloudflare/` is the only way into the bucket. It accepts links signed with a secret
that only it and the studio know, so no Cloudflare API keys are stored on the server.

```sh
cd cloudflare
npx wrangler login
npx wrangler r2 bucket create mayam-videos
npx wrangler deploy                    # prints the address for R2_URL
npx wrangler secret put LINK_SECRET    # paste a long random value, the same as R2_SECRET
```

Each finished video and its poster are copied to `videos/{id}/` in the bucket, including videos
made before R2 was set up. A failed upload is tried again within a minute. The local file is
played while it exists. Otherwise the server checks who is asking and sends the player to a
signed link that works for 6 hours. Deleting a video, or its retention limit, also removes it
from the bucket. One video can be up to 100 MB on
Cloudflare's free plan. The database, uploaded PDFs and scripts stay on the server, so back up
that folder.

To show a video on the landing page, copy it to where anyone can watch it, then add it to
`index.html` and `about.html`. Read the script and watch the video first, because it becomes public.

```sh
python -m backend.bucket ~/SarvamPapers/videos/VIDEO_ID public-name
```

### Before other people can use it

Built in: sign-in, private videos per person, daily and queue limits, a queue that
survives restarts, and a retention setting. An interrupted video resumes without paying
again for steps that finished. It is given up after three interrupted attempts.

Still to decide and do:

* Set `MAYAM_TOKENS`, and put the service behind HTTPS. Without `MAYAM_TOKENS` anyone
  who can reach the port can spend your credits. Keep it on loopback in that case.
  Videos made before sign-in was on belong to no account, so they stop being listed.
* Access keys are handed out by hand. Public sign-up needs an identity provider.
* Videos and uploads are on the server's disk. Back up the volume, or move them to
  object storage when one server is not enough.
* Run one process. Videos are made one at a time, and a second process would restart
  jobs the first one is working on.
* The imported paper library is shared by everyone who can sign in. Uploads are private.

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

The landing page is a static site at the root of this repository. `index.html` and `reels.js` are the home page, which plays the public videos like reels. `about.html` and `script.js` explain the project. Both use `styles.css` and `fonts/`. There is no build step and nothing to install.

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

## Paper library API

Install requirements.txt as above, then run from the repository root.

```sh
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8077
```

Open http://127.0.0.1:8077/docs to try the endpoints. The API uses the same
~/SarvamPapers library as the CLI. Set SARVAM_PAPERS_DIR before startup to
change it. Use one worker and one instance for rate limiting and writes.
Keep it on loopback unless sign-in is on.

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
