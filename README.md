
# Sarvam Mayam

Sarvam Mayam is an AI-powered platform that converts research papers into interactive videos using Sarvam AI.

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

Run it locally:

```sh
python3 -m http.server 8000
```

Then open http://localhost:8000.

Deploy it on Vercel: import this repository, set the framework preset to **Other**, leave the build command and output directory empty, and deploy.

The Anek Latin font in `fonts/` is licensed under the SIL Open Font License (`fonts/OFL.txt`).
