---
name: paper-scene
description: Design, render and check one animated picture that explains an idea from a research paper, using Hyperframes (HTML rendered to video). Use for every request to make a picture.
---

# One animated picture

The app makes a narrated vertical video. You make the moving picture in the middle of one scene. The app adds the
title above it, the captions below it and the voice, so never draw a title, captions, page numbers or a logo.

Hyperframes opens `index.html`, moves one paused GSAP timeline to each frame and captures it.

## Work loop

1. Run `sh /scratch/skills/paper-scene/setup.sh /scratch/work/scene` once. It installs everything.
2. Decide what the viewer will see change, in two sentences at most. Then write `/scratch/work/scene/index.html`
   straight away, starting from `starter.html`. Don't plan at length. Looking at a render teaches you more.
3. Run `cd /scratch/work/scene && ./render.sh 1 3 5 7` with stills at the times that matter, in the foreground with a
   timeout of 280 seconds. Each successful render also goes to `/scratch/output`, which delivers it.
4. Open the stills as images and look for overlap, cut-off or tiny text, empty areas, unclear meaning, bad timing and
   anything that looks measured but isn't.
5. Fix what you found and render again. Make two renders, or three if something is still wrong. Then stop, and answer
   with one sentence.

## Rules the renderer needs

- Keep `data-composition-id="scene"`, `data-width="1080"` and `data-height="900"`. Set `data-duration` on the root and
  on the section to the exact length you were given.
- Build one `gsap.timeline({ paused: true })`, place every tween at an absolute second, and register it last:
  `window.__timelines["scene"] = tl`.
- Everything is a function of timeline time. No `Date.now()`, unseeded `Math.random()`, timers,
  `requestAnimationFrame`, `repeat: -1`, CSS transitions or CSS animations.
- No network. Use only the files in the folder. Draw with HTML, inline SVG or canvas.
- Use `fromTo` for entrances. Don't put a CSS transform on something GSAP moves.

## Layout

- The picture is 1080 by 900. Keep everything inside a 66px side margin and a 40px top and bottom margin.
- Fill the space: the main objects together should span most of the width and height.
- Text is 40px or larger. Nothing may touch, overlap or cover something else, also halfway through a move. Give copies
  of an object their own places before you animate them.
- At most five things and five labels on screen at once. Remove what the narration has finished with.
- Colours: ground #15161a, text #ffffff, quiet text #a3a6b1, neutral shapes #767986, accent #ffd93b. The ground must
  stay exactly #15161a, with no border or panel around the picture. Use the accent only for what the scene is about.
  No gradients, glows or shadows.

## Design

- Show the thing happening, not a list of words. The viewer should follow it with the sound off.
- Write for someone who has never studied this. Label things with plain words, such as "small add-on", not with bare
  symbols or shapes such as "r × d". Two or three words for each label.
- Objects keep their identity. Something that appears early should move, grow, split or join later.
- Start each change when the narration says it. The picture must never stand still for two seconds, except at the very
  end. While a longer sentence is spoken, keep building: fill a grid cell by cell, move data along a path, count up.
  Don't fill the time with breathing, floating or pulsing.
- Give the key moment time. A join, a split or a transformation takes at least 1.2 seconds, uses the full
  width, and leaves a visible trace: what was added should still be seen in the result.
- Arrivals ease out over 0.5 to 0.9 seconds (`power3.out`, `expo.out`). Moves use `power2.inOut`. Don't bring every
  element in the same way.
- The last frame makes sense alone and holds still for the final second.

## Honesty

This explains real research, so a wrong picture is worse than a plain one.

- Use only facts and numbers you were given.
- Words in [square brackets] are instructions for you. Never write them on the picture.
- Bars, lines, axes, gauges and percentages are measurements. Draw them only for values listed in the content, to one
  scale that starts at zero, with the number next to each. Never guess a height, even for "better" or "similar".
- Without values, show the claim with objects instead: a scale that balances, one box next to a hundred, a path that
  gets shorter. It must not look like a chart.
- If values have different measures, such as a size and a score, don't put them on one scale. Show the ones the
  narration compares.
