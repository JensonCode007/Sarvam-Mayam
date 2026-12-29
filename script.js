// Drives the "paper to video" illustration. Progress runs from 0 to 5, one unit per step.
// Without JavaScript the page shows the finished frame and no controls.
(() => {
  const STEPS = ["Upload", "Extract", "Narrate", "Draw", "Combine"];
  const SECONDS_PER_STEP = 2.2;
  const BARS = 64;

  const demo = document.getElementById("demo");
  const range = demo.querySelector("input");
  const play = demo.querySelector(".play");
  const stops = [...demo.querySelectorAll(".stops button")];
  const marks = [...demo.querySelectorAll("mark")];
  const arcs = [...demo.querySelectorAll(".arcs path")];
  const words = demo.querySelector(".words");
  const caption = demo.querySelector(".caption");
  const wave = demo.querySelector(".wave");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  const clamp = (n) => Math.min(1, Math.max(0, n));
  // Progress of item i when count items run one after another within p.
  const turn = (p, i, count) => clamp(p * count - i);

  const bars = Array.from({ length: BARS }, (_, i) => {
    const height = 6 + 32 * Math.abs(Math.sin(i * 0.9) * Math.cos(i * 0.23 + 0.6));
    const bar = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    bar.setAttribute("x", i * 10 + 2);
    bar.setAttribute("width", 5);
    wave.append(bar);
    return { bar, height };
  });

  const spoken = caption.textContent.split(" ").map((word) => {
    const span = document.createElement("span");
    span.textContent = word;
    return span;
  });
  caption.replaceChildren(...spoken.flatMap((span, i) => (i ? [" ", span] : [span])));

  function render(t) {
    const [upload, extract, narrate, draw, combine] = STEPS.map((_, i) => clamp(t - i));
    const step = Math.max(0, Math.ceil(t) - 1);

    demo.style.setProperty("--upload", upload);
    demo.style.setProperty("--narrate", narrate);
    marks.forEach((mark, i) => mark.style.setProperty("--p", turn(extract, i, marks.length)));
    bars.forEach(({ bar, height }, i) => {
      const h = height * turn(narrate, i, BARS);
      bar.setAttribute("height", h);
      bar.setAttribute("y", 20 - h / 2);
      bar.classList.toggle("played", combine > 0 && i / BARS < combine);
    });
    words.style.opacity = clamp(draw * 4);
    arcs.forEach((arc, i) => {
      const p = turn(clamp(draw * 1.25 - 0.25), i, arcs.length);
      arc.style.strokeDashoffset = 1 - p;
      arc.style.visibility = p > 0 ? "visible" : "hidden";
    });
    spoken.forEach((span, i) => span.classList.toggle("said", combine > 0 && i / spoken.length < combine));

    range.value = t;
    range.setAttribute("aria-valuetext", STEPS[step]);
    stops.forEach((stop, i) => {
      if (i === step) stop.setAttribute("aria-current", "step");
      else stop.removeAttribute("aria-current");
    });
  }

  let frame = 0;

  function pause() {
    cancelAnimationFrame(frame);
    frame = 0;
    play.textContent = "Play";
  }

  function start() {
    const from = Number(range.value) >= STEPS.length ? 0 : Number(range.value);
    let began;
    play.textContent = "Pause";
    const tick = (now) => {
      began ??= now;
      const t = Math.min(STEPS.length, from + (now - began) / 1000 / SECONDS_PER_STEP);
      // With reduced motion, show each finished step in turn instead of animating.
      render(calm.matches ? Math.min(STEPS.length, Math.floor(t) + 1) : t);
      if (t < STEPS.length) frame = requestAnimationFrame(tick);
      else pause();
    };
    frame = requestAnimationFrame(tick);
  }

  play.addEventListener("click", () => (frame ? pause() : start()));
  range.addEventListener("input", () => {
    pause();
    render(Number(range.value));
  });
  stops.forEach((stop, i) =>
    stop.addEventListener("click", () => {
      pause();
      render(i + 1);
    })
  );

  demo.querySelector(".controls").hidden = false;
  render(STEPS.length);
})();

// Only one video plays at a time.
(() => {
  const videos = [...document.querySelectorAll(".reels video")];
  for (const video of videos) {
    video.addEventListener("play", () => videos.forEach((other) => other !== video && other.pause()));
  }
})();
