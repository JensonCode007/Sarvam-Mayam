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

// Opens the videos full screen, one after another like reels.
// Without this script each video is an ordinary player on the page.
(() => {
  const viewer = document.getElementById("viewer");
  if (!viewer.showModal) return;

  const cards = [...document.querySelectorAll(".reels li")];
  const feed = viewer.querySelector(".feed");
  const player = viewer.querySelector(".player");
  const video = player.querySelector("video");
  const tap = player.querySelector(".tap");
  const say = player.querySelector(".say");
  const seek = player.querySelector("input");
  const count = viewer.querySelector(".count");
  const up = viewer.querySelector(".up");
  const down = viewer.querySelector(".down");
  const mute = viewer.querySelector(".mute");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  let current = -1; // the video on screen
  let target = 0; // where the arrows are heading, which can be ahead of the scrolling
  let blocked = false; // the browser refused to start with sound

  const reels = cards.map((card, i) => {
    const small = card.querySelector("video");
    const title = card.querySelector("h3").textContent;
    const open = document.createElement("button");
    open.type = "button";
    open.className = "open";
    open.setAttribute("aria-label", `Watch: ${title}`);
    open.innerHTML = '<span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12.5-7.5z"/></svg>Watch</span>';
    open.addEventListener("click", () => show(i));
    small.controls = false;
    small.setAttribute("aria-hidden", "true");
    small.after(open);

    const reel = document.createElement("article");
    reel.className = "reel";
    const frame = document.createElement("div");
    frame.className = "frame";
    const poster = new Image();
    poster.alt = "";
    poster.loading = "lazy";
    poster.src = small.poster;
    const about = document.createElement("div");
    about.className = "about";
    about.append(...[...card.querySelectorAll("h3, p")].map((part) => part.cloneNode(true)));
    about.querySelectorAll("a").forEach((link) => {
      link.target = "_blank";
      link.rel = "noopener";
      link.addEventListener("click", () => video.pause());
    });
    frame.append(poster, about);
    reel.append(frame);
    feed.append(reel);
    return { reel, frame, source: small.querySelector("source").src };
  });

  const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  function show(i) {
    viewer.showModal();
    history.pushState({ viewer: true }, "");
    feed.scrollTo({ top: reels[i].reel.offsetTop, behavior: "instant" });
    feed.focus({ preventScroll: true });
    turnTo(i);
  }

  // One player moves from reel to reel. Phones that allow sound only after a tap then keep it on.
  function turnTo(i) {
    if (i === current) return;
    current = target = i;
    const held = player.contains(document.activeElement);
    reels.forEach(({ reel }, n) => (reel.inert = n !== i));
    reels[i].frame.append(player);
    if (held) feed.focus({ preventScroll: true });
    video.src = reels[i].source;
    seek.value = 0;
    seek.style.setProperty("--p", 0);
    count.textContent = `${i + 1} of ${reels.length}`;
    up.setAttribute("aria-disabled", i === 0);
    down.setAttribute("aria-disabled", i === reels.length - 1);
    play();
  }

  async function play() {
    const source = video.src;
    if (video.error) video.load();
    say.textContent = "";
    player.dataset.state = "loading";
    try {
      await video.play();
    } catch (error) {
      if (error.name !== "NotAllowedError" || source !== video.src) return;
      if (video.muted) {
        player.dataset.state = "paused";
        return;
      }
      blocked = true;
      video.muted = true;
      play();
    }
  }

  function toggle() {
    if (blocked && !video.paused) video.muted = false;
    else if (video.paused || video.error) play();
    else video.pause();
  }

  function go(step) {
    target = Math.min(reels.length - 1, Math.max(0, target + step));
    feed.scrollTo({ top: reels[target].reel.offsetTop, behavior: calm.matches ? "instant" : "smooth" });
  }

  function label() {
    const stopped = player.dataset.state === "paused" || player.dataset.state === "failed";
    tap.setAttribute("aria-label", blocked ? "Turn sound on" : stopped ? "Play" : "Pause");
    mute.setAttribute("aria-label", video.muted ? "Turn sound on" : "Mute");
    mute.classList.toggle("muted", video.muted);
  }

  function state(name, words = "") {
    if (current < 0) return;
    player.dataset.state = name;
    say.textContent = words;
    label();
  }

  video.addEventListener("playing", () => state("playing", blocked ? "Tap for sound" : ""));
  video.addEventListener("pause", () => video.error || state("paused"));
  video.addEventListener("waiting", () => state("loading", "Loading"));
  video.addEventListener("error", () => state("failed", "This video did not load. Tap to try again."));
  video.addEventListener("volumechange", () => {
    if (!video.muted && blocked) {
      blocked = false;
      say.textContent = "";
    }
    label();
  });
  video.addEventListener("timeupdate", () => {
    if (!video.duration) return;
    const p = video.currentTime / video.duration;
    seek.value = p * 1000;
    seek.style.setProperty("--p", p);
    seek.setAttribute("aria-valuetext", `${clock(video.currentTime)} of ${clock(video.duration)}`);
  });
  seek.addEventListener("input", () => {
    if (!video.duration) return;
    seek.style.setProperty("--p", seek.value / 1000);
    video.currentTime = (seek.value / 1000) * video.duration;
  });

  tap.addEventListener("click", toggle);
  up.addEventListener("click", () => go(-1));
  down.addEventListener("click", () => go(1));
  mute.addEventListener("click", () => (video.muted = !video.muted));
  viewer.querySelector(".close").addEventListener("click", () => viewer.close());

  viewer.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const act = {
      ArrowDown: () => go(1),
      PageDown: () => go(1),
      ArrowUp: () => go(-1),
      PageUp: () => go(-1),
      m: () => (video.muted = !video.muted),
      // On a button or link, Space presses it.
      " ": event.target === feed || event.target === seek ? toggle : null,
    }[event.key];
    if (!act) return;
    event.preventDefault();
    act();
  });

  const seen = new IntersectionObserver(
    (entries) => entries.forEach((entry) => {
      if (viewer.open && entry.intersectionRatio >= 0.9) turnTo(reels.findIndex(({ reel }) => reel === entry.target));
    }),
    { root: feed, threshold: 0.9 }
  );
  reels.forEach(({ reel }) => seen.observe(reel));
  // Stay on the same video when the phone is turned.
  new ResizeObserver(() => {
    if (current >= 0) feed.scrollTo({ top: reels[current].reel.offsetTop, behavior: "instant" });
  }).observe(feed);

  // The phone's back button closes the viewer instead of leaving the page.
  viewer.addEventListener("close", () => {
    current = -1;
    video.pause();
    video.removeAttribute("src");
    video.load();
    if (history.state?.viewer) history.back();
  });
  addEventListener("popstate", () => viewer.open && viewer.close());
  if (history.state?.viewer) history.replaceState(null, "");
})();
