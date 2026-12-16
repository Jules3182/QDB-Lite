const params = new URLSearchParams(window.location.search);
const requestedInterval = params.has("interval") ? Number.parseInt(params.get("interval"), 10) : null;
const kiosk = document.getElementById("kiosk");
const progress = document.querySelector(".kiosk-progress");
const progressFill = document.getElementById("kiosk-progress-fill");
let intervalSeconds = 45;
let lastQuoteId = null;
let rotating = false;
let loadedQuote = false;
let deadline = 0;
let frameId = null;
let rotationTimer = null;
let lastAriaUpdate = 0;

function animateProgress(now) {
  const duration = intervalSeconds * 1000;
  const remaining = Math.max(0, deadline - now);
  const elapsed = duration - remaining;
  const fraction = Math.min(1, elapsed / duration);
  progressFill.style.transform = `scaleX(${fraction})`;
  if (now - lastAriaUpdate > 250 || fraction === 1) {
    progress.setAttribute("aria-valuenow", String(Math.round(fraction * 100)));
    lastAriaUpdate = now;
  }
  if (remaining > 0) frameId = requestAnimationFrame(animateProgress);
}

function startCountdown() {
  if (rotationTimer) window.clearTimeout(rotationTimer);
  if (frameId !== null) cancelAnimationFrame(frameId);
  progressFill.style.transform = "scaleX(0)";
  progress.setAttribute("aria-valuenow", "0");
  lastAriaUpdate = 0;
  deadline = performance.now() + intervalSeconds * 1000;
  frameId = requestAnimationFrame(animateProgress);
  rotationTimer = window.setTimeout(() => rotateQuote(), intervalSeconds * 1000);
}

async function rotateQuote() {
  if (rotating) return;
  rotating = true;
  if (loadedQuote) {
    kiosk.classList.add("is-fading");
    await new Promise((resolve) => window.setTimeout(resolve, 350));
  }
  try {
    const exclude = lastQuoteId === null ? "" : `?exclude=${lastQuoteId}`;
    const response = await fetch(`/api/quotes/random${exclude}`);
    if (!response.ok) throw new Error("Add quotes in Manage quotes to start the kiosk.");
    const quote = await response.json();
    document.getElementById("kiosk-quote").textContent = `“${quote.text}”`;
    document.getElementById("kiosk-author").textContent = `— ${quote.author}${quote.year ? ` · ${quote.year}` : ""}`;
    lastQuoteId = quote.id;
    loadedQuote = true;
  } catch (error) {
    document.getElementById("kiosk-quote").textContent = error.message;
    document.getElementById("kiosk-author").textContent = "";
  } finally {
    requestAnimationFrame(() => kiosk.classList.remove("is-fading"));
    rotating = false;
    startCountdown();
  }
}

async function startKiosk() {
  try {
    const response = await fetch("/config.json", { cache: "no-store" });
    if (response.ok) {
      const config = await response.json();
      const configuredInterval = Number.parseInt(config?.kiosk?.rotation_seconds, 10);
      if (Number.isFinite(configuredInterval)) intervalSeconds = Math.min(Math.max(configuredInterval, 5), 3600);
    }
  } catch (_) {}
  if (Number.isFinite(requestedInterval)) intervalSeconds = Math.min(Math.max(requestedInterval, 5), 3600);
  rotateQuote();
}

startKiosk();
