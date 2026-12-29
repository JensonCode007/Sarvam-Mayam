// The home page: one video at a time, full screen, like reels.
// Without this script each video is an ordinary player in the same feed.
(() => {
  const feed = document.querySelector(".feed");
  const player = document.querySelector(".player");
  const video = player.querySelector("video");
  const tap = player.querySelector(".tap");
  const say = player.querySelector(".say");
  const seek = player.querySelector("input");
  const tools = document.querySelector(".tools");
  const count = tools.querySelector(".count");
  const up = tools.querySelector(".up");
  const down = tools.querySelector(".down");
  const mute = player.querySelector(".mute");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  let current = -1; // the video on screen
  let target = 0; // where the arrows are heading, which can be ahead of the scrolling
  let silent = true; // muted because browsers allow sound only after a tap, not because the visitor chose it
  let wanted = null; // where the seek bar was put before the video had loaded
  let resume = false; // it was playing when the visitor left the page
  let started = !calm.matches; // with reduced motion nothing plays until the visitor starts it

  const reels = [...feed.querySelectorAll(".reel")].map((reel, i) => {
    const plain = reel.querySelector("video");
    const poster = new Image();
    poster.alt = "";
    poster.loading = i ? "lazy" : "eager";
    poster.src = plain.poster;
    const source = plain.src;
    plain.replaceWith(poster);
    reel.querySelectorAll('a[href^="http"]').forEach((link) => {
      link.target = "_blank";
      link.rel = "noopener";
      link.addEventListener("click", () => video.pause());
    });
    return { reel, source, frame: reel.querySelector(".frame") };
  });

  const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const place = (i, behavior) => feed.scrollTo({ top: reels[i].reel.offsetTop - reels[0].reel.offsetTop, behavior });
  const named = () => reels.findIndex(({ reel }) => `#${reel.id}` === location.hash);

  // One player moves from reel to reel. Phones that allow sound only after a tap then keep it on.
  function turnTo(i) {
    if (i === current) return;
    const first = current < 0;
    current = target = i;
    const held = player.contains(document.activeElement);
    reels.forEach(({ reel }, n) => (reel.inert = n !== i));
    reels[i].frame.append(player);
    if (held) feed.focus({ preventScroll: true });
    video.src = reels[i].source;
    wanted = null;
    seek.value = 0;
    seek.style.setProperty("--p", 0);
    count.textContent = `${i + 1} of ${reels.length}`;
    up.setAttribute("aria-disabled", i === 0);
    down.setAttribute("aria-disabled", i === reels.length - 1);
    if (!first) history.replaceState(null, "", `#${reels[i].reel.id}`); // the address can be shared
    if (started) play();
    else state("paused");
  }

  async function play() {
    const source = video.src;
    started = true;
    if (video.error) video.load();
    state("loading");
    try {
      await video.play();
    } catch (error) {
      if (error.name !== "NotAllowedError" || source !== video.src) return;
      if (video.muted) {
        state("paused");
        return;
      }
      silent = true;
      video.muted = true;
      play();
    }
  }

  function toggle() {
    const stopped = video.paused || video.error;
    const quiet = silent;
    if (quiet) sound(true);
    if (stopped) play();
    else if (!quiet) video.pause();
  }

  function sound(on) {
    video.muted = !on;
    if (on) silent = false;
    if (player.dataset.state === "playing") say.textContent = "";
    label();
  }

  function go(step) {
    target = Math.min(reels.length - 1, Math.max(0, target + step));
    place(target, calm.matches ? "instant" : "smooth");
  }

  function label() {
    const stopped = player.dataset.state === "paused" || player.dataset.state === "failed";
    tap.setAttribute("aria-label", stopped ? "Play" : silent ? "Turn sound on" : "Pause");
    mute.setAttribute("aria-label", video.muted ? "Turn sound on" : "Mute");
    mute.classList.toggle("muted", video.muted);
  }

  function state(name, words = "") {
    player.dataset.state = name;
    say.textContent = words;
    label();
  }

  video.addEventListener("playing", () => state("playing", silent ? "Tap for sound" : ""));
  video.addEventListener("pause", () => video.error || state("paused"));
  video.addEventListener("waiting", () => state("loading", "Loading"));
  video.addEventListener("error", () => state("failed", "This video did not load. Tap to try again."));
  video.addEventListener("volumechange", label);
  video.addEventListener("loadedmetadata", () => {
    if (wanted !== null) video.currentTime = wanted * video.duration;
    wanted = null;
  });
  video.addEventListener("timeupdate", () => {
    if (!video.duration) return;
    const p = video.currentTime / video.duration;
    seek.value = p * 1000;
    seek.style.setProperty("--p", p);
    seek.setAttribute("aria-valuetext", `${clock(video.currentTime)} of ${clock(video.duration)}`);
  });
  seek.addEventListener("input", () => {
    const p = seek.value / 1000;
    seek.style.setProperty("--p", p);
    if (video.duration) video.currentTime = p * video.duration;
    else wanted = p;
  });

  tap.addEventListener("click", toggle);
  up.addEventListener("click", () => go(-1));
  down.addEventListener("click", () => go(1));
  mute.addEventListener("click", () => sound(video.muted));

  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    // On a button or link, Space and Enter press it.
    const free = [document.body, feed, seek].includes(event.target);
    const act = {
      ArrowDown: () => go(1),
      PageDown: () => go(1),
      ArrowUp: () => go(-1),
      PageUp: () => go(-1),
      " ": free ? toggle : null,
    }[event.key];
    if (!act) return;
    event.preventDefault();
    act();
  });

  player.hidden = tools.hidden = false;
  document.body.classList.add("ready");
  place(Math.max(0, named()), "instant");
  turnTo(Math.max(0, named()));

  const seen = new IntersectionObserver(
    (entries) => entries.forEach((entry) => {
      if (entry.intersectionRatio >= 0.9) turnTo(reels.findIndex(({ reel }) => reel === entry.target));
    }),
    { root: feed, threshold: 0.9 }
  );
  reels.forEach(({ reel }) => seen.observe(reel));
  // Stay on the same video when the phone is turned.
  new ResizeObserver(() => place(current, "instant")).observe(feed);
  // Browsers pause the video when the visitor leaves and keep the page for the back button.
  addEventListener("pagehide", () => (resume = !video.paused));
  addEventListener("pageshow", (event) => event.persisted && resume && play());
  addEventListener("hashchange", () => named() >= 0 && place(named(), "instant"));
})();
