/* Jarvis adds this to a site only while it is shown on this PC. It shows how the building goes on, puts in what has been
   written so far, loads the page again when its files have changed, and tells Jarvis about errors in the page. */
(() => {
"use strict";
const own = document.currentScript;
const base = location.pathname.replace(/[^/]*$/, "");
/* The colour of Jarvis's own window now. Its styles are written in #4fd2ff. */
const neon = /^#[0-9a-f]{6}$/i.test(own.dataset.neon || "") ? own.dataset.neon : "#4fd2ff";
const coloured = (text) => text.replaceAll("#4fd2ff", neon);
const kept = (name, value) => {
  try {
    const before = sessionStorage.getItem(`live-${name}`);
    if (value === null) sessionStorage.removeItem(`live-${name}`);
    else if (value !== undefined) sessionStorage.setItem(`live-${name}`, JSON.stringify(value));
    return JSON.parse(before);
  } catch {
    return null;
  }
};

/* ---- errors ---- */

let reports = [];
let sending = 0;

function report(text) {
  reports.push(String(text).slice(0, 600));
  clearTimeout(sending);
  sending = setTimeout(() => {
    fetch(`${base}_report`, { method: "POST", body: JSON.stringify(reports.splice(0, 20)), keepalive: true }).catch(() => {});
  }, 250);
}

const placeOf = (file, line) => (file ? ` (${file.split("/").pop().split("?")[0]}, line ${line})` : "");
const told = (value) => {
  if (!(value instanceof Error)) return typeof value === "object" ? JSON.stringify(value) : String(value);
  const at = /([\w.-]+\.(?:js|html))(?:\?[^:]*)?:(\d+)/.exec((value.stack || "").replace(/.*base\.js.*/g, ""));
  return `${value.name}: ${value.message}${at ? ` (${at[1]}, line ${at[2]})` : ""}`;
};
addEventListener("error", (event) => {
  if (event.target && event.target !== window) {
    const address = event.target.currentSrc || event.target.src || event.target.href || "";
    if (address && !address.startsWith("data:")) report(`Couldn't be loaded: ${address.replace(location.origin + base, "")}`);
  } else {
    report(event.message + placeOf(event.filename, event.lineno));
  }
}, true);
addEventListener("unhandledrejection", (event) => report(told(event.reason)));
const plainError = console.error;
console.error = (...values) => {
  plainError.apply(console, values);
  report(values.map(told).join(" "));
};

/* ---- the frame of Jarvis around the page ---- */

const host = document.createElement("jarvis-live");
const shadow = host.attachShadow({ mode: "open" });
shadow.innerHTML = coloured(`<style>
  :host { all: initial; }
  * { box-sizing: border-box; margin: 0; }
  .plan { --edge: clamp(20px, 4.4vw, 64px); position: fixed; inset: 0; z-index: 2147483000; overflow: hidden; display: grid;
    grid-template-columns: minmax(300px, 6fr) 7fr; color: #cfefff; font: 400 16px/1.5 "Segoe UI", system-ui, sans-serif;
    background: linear-gradient(#4fd2ff12 1px, transparent 1px) 0 0 / 100% 32px, linear-gradient(90deg, #4fd2ff12 1px, transparent 1px) 0 0 / 32px 100%,
    radial-gradient(120% 90% at 30% 20%, #0b2036, #040a14 75%); transition: opacity .55s ease, transform .55s ease; }
  .plan[hidden] { display: none; }
  .plan.is-leaving { opacity: 0; transform: scale(1.03); pointer-events: none; }
  .left { position: relative; isolation: isolate; min-width: 0; padding: var(--edge); display: grid; align-content: center; justify-items: start; }
  .left::before { content: ""; position: absolute; inset: 0; z-index: -1; background: var(--brand); transform: scaleX(0); transform-origin: left; transition: transform .8s cubic-bezier(.2, .8, .2, 1); }
  .ring { width: 74px; height: 74px; margin-bottom: 26px; }
  .ring circle { fill: none; stroke: #4fd2ff; stroke-linecap: round; transform-origin: 50% 50%; }
  .ring .a { stroke-width: 3; stroke-dasharray: 60 140; animation: turn 1.7s linear infinite; }
  .ring .b { stroke-width: 1.5; stroke-dasharray: 6 9; opacity: .55; animation: turn 9s linear infinite reverse; }
  .ring .c { stroke-width: 6; stroke-dasharray: 18 110; opacity: .4; animation: turn 3.1s linear infinite reverse; }
  .say { color: #6fb9dc; font-size: 15px; }
  h1 { margin: 6px 0 10px; font-size: clamp(34px, 5.4vw, 68px); line-height: 1.04; font-weight: 700; letter-spacing: -.02em; color: #f2fbff; overflow-wrap: anywhere; }
  .tagline { max-width: 30ch; margin-bottom: 14px; font-size: clamp(17px, 1.7vw, 23px); line-height: 1.35; }
  .tagline:empty { display: none; }
  .idea { max-width: 52ch; color: #a9d3e8; font-size: 14.5px; min-height: 4.5em; }
  .colours { display: flex; margin: 22px 0 0; height: 44px; }
  .colours i { width: 52px; animation: rise .4s both; }
  .right { min-width: 0; padding: var(--edge); display: grid; align-content: center; gap: 26px; overflow: hidden; }
  .sheets { display: flex; flex-wrap: wrap; gap: 18px 16px; }
  .photos { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 8px; }
  .photos:empty { display: none; }
  .photos img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; animation: rise .5s both; }
  .sheet { flex: 1 1 128px; max-width: 220px; animation: rise .4s both; }
  .sheet b { display: block; margin-bottom: 6px; font-weight: 600; font-size: 13px; color: #8fd8f7; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sheet div { border: 1px solid #4fd2ff66; padding: 6px; display: grid; gap: 5px; min-height: 60px; }
  .sheet span { display: block; padding: 7px 8px; border: 1px solid #4fd2ff40; background: #4fd2ff12; font-size: 11.5px; line-height: 1.25; color: #b9e6f8;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; animation: rise .35s both; }
  .plan.is-own { background: var(--bg); color: var(--ink); font-family: var(--font-body), "Segoe UI", sans-serif; }
  .is-own .left::before { transform: none; }
  .is-own .left, .is-own h1, .is-own .say, .is-own .idea { color: var(--on-brand); }
  .is-own h1 { font-family: var(--font-display); font-weight: var(--display-weight); letter-spacing: var(--tracking); line-height: 1; font-size: clamp(40px, 7vw, 104px); }
  .is-own .ring circle { stroke: var(--on-brand); }
  .is-own .colours i { outline: 1px solid color-mix(in srgb, var(--on-brand) 35%, transparent); outline-offset: -1px; }
  .is-own .sheet b { color: var(--muted); }
  .is-own .sheet div { border-color: var(--line-strong); border-radius: var(--radius-s); background: var(--surface); }
  .is-own .sheet span { border-color: transparent; border-radius: calc(var(--radius-s) / 2); background: var(--sunken); color: var(--ink); }
  .is-own .photos img { border-radius: var(--radius-s); }
  .pill { position: fixed; z-index: 2147483001; left: 50%; bottom: 18px; transform: translateX(-50%); display: flex; align-items: center; gap: 11px; max-width: calc(100vw - 32px);
    padding: 9px 18px 9px 11px; border: 1px solid #4fd2ff66; border-radius: 99px; background: #061423f2; color: #dff5ff; font: 500 14px/1.3 "Segoe UI", system-ui, sans-serif;
    box-shadow: 0 10px 34px #0007; transition: opacity .4s, transform .4s; }
  .pill[hidden] { display: flex; opacity: 0; transform: translate(-50%, 16px); pointer-events: none; }
  .pill svg { flex: none; width: 24px; height: 24px; transform: rotate(-90deg); }
  .pill circle { fill: none; stroke-width: 3; stroke: #4fd2ff33; }
  .pill .now { stroke: #4fd2ff; stroke-linecap: round; transition: stroke-dashoffset .5s; }
  .pill.is-busy svg { animation: turn 1.3s linear infinite; }
  .pill span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @keyframes turn { to { transform: rotate(360deg); } }
  @keyframes rise { from { opacity: 0; transform: translateY(10px); } }
  @media (max-width: 760px) { .plan { grid-template-columns: 1fr; align-content: start; } .sheet { flex-basis: 40%; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
</style>
<div class="plan" hidden><div class="left">
  <svg class="ring" viewBox="0 0 80 80"><circle class="b" cx="40" cy="40" r="37"/><circle class="a" cx="40" cy="40" r="31"/><circle class="c" cx="40" cy="40" r="22"/></svg>
  <p class="say"></p><h1></h1><p class="tagline"></p><p class="idea"></p><div class="colours"></div></div>
  <div class="right"><div class="sheets"></div><div class="photos"></div></div></div>
<div class="pill" hidden><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle class="now" cx="12" cy="12" r="9" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100"/></svg><span></span></div>`);
document.documentElement.append(host);
const find = (selector) => shadow.querySelector(selector);
const sheet = document.createElement("style");
sheet.textContent = coloured(`
  .live-waiting { position: relative; min-height: clamp(120px, 24vh, 240px); margin: 14px var(--gutter, 20px); border-radius: var(--radius, 12px);
    border: 1.5px dashed color-mix(in srgb, var(--brand, #4fd2ff) 45%, transparent); background: color-mix(in srgb, var(--brand, #4fd2ff) 5%, transparent); }
  .live-waiting::after { content: attr(data-live); position: absolute; inset: 0; display: grid; place-items: center; padding: 12px; text-align: center;
    color: var(--brand-ink, #4fd2ff); font: 600 15px/1.3 var(--font-body, system-ui); }
  :is(header, footer, nav).live-waiting { min-height: 72px; }
  .live-writing :is(div, ul, ol, section, nav, p):empty { min-height: 72px; border-radius: 8px; background: linear-gradient(100deg, #8882 40%, #8884 50%, #8882 60%) 0 0 / 300% 100%; animation: live-shine 1.3s linear infinite; }
  @keyframes live-shine { from { background-position: 100% 0; } to { background-position: 0 0; } }`);
document.head ? document.head.append(sheet) : document.documentElement.append(sheet);

function showPlan(event) {
  kept("plan", event);
  find(".plan").classList.toggle("is-own", Boolean(event.is_own));
  find("h1").textContent = event.name || "";
  find(".tagline").textContent = event.tagline || "";
  find(".idea").textContent = event.idea || "";
  const colours = find(".colours");
  (event.colours || []).forEach((colour, index) => {
    const one = colours.children[index] || colours.appendChild(document.createElement("i"));
    one.style.background = colour;
  });
  for (const page of event.pages || []) {
    const id = `sheet-${page.name}`;
    let made = shadow.getElementById(id);
    if (!made) {
      made = Object.assign(document.createElement("section"), { id, className: "sheet" });
      made.append(Object.assign(document.createElement("b"), { textContent: page.title }), document.createElement("div"));
      find(".sheets").append(made);
    }
    const list = made.lastChild;
    page.parts.forEach((title, index) => {
      if (!list.children[index]) list.append(Object.assign(document.createElement("span"), { textContent: title }));
    });
  }
  for (const [id, title] of Object.entries(event.titles || {})) {
    const root = document.querySelector(`[data-part="${id}"]`);
    if (root) root.dataset.live = title;
  }
}

let leaving = 0;

function showPhase({ phase, text, share }) {
  const plan = find(".plan");
  if (phase === "planning") {
    clearTimeout(leaving);
    plan.hidden = false;
    plan.classList.remove("is-leaving");
    find(".say").textContent = text;
    kept("overlay", true);
  } else {
    leavePlan();
  }
  const pill = find(".pill");
  find(".pill span").textContent = text;
  find(".pill .now").style.strokeDashoffset = 100 - 100 * (share ?? 0.3);
  pill.classList.toggle("is-busy", share === undefined || share === null);
  pill.hidden = phase === "planning" || phase === "idle";
  if (phase === "ready" || phase === "failed") setTimeout(() => (pill.hidden = true), phase === "ready" ? 5000 : 12000);
}

function leavePlan() {
  const plan = find(".plan");
  if (plan.hidden) return;
  kept("overlay", null);
  leaving = setTimeout(() => {
    plan.classList.add("is-leaving");
    leaving = setTimeout(() => (plan.hidden = true), 600);
  }, 350);
}

if (kept("overlay")) {
  find(".plan").hidden = false;
  showPlan(kept("plan") || {});
}

/* ---- the page itself ---- */

const rootOf = (id) => document.querySelector(`[data-part="${id}"]`);

function markWaiting() {
  for (const root of document.querySelectorAll("[data-part]")) {
    if (!root.childElementCount && root.nodeName !== "DIALOG") root.classList.add("live-waiting");
  }
}

function putStyle({ id, css, order }) {
  let style = document.querySelector(`style[data-live-part="${id}"]`);
  if (!style) {
    style = document.createElement("style");
    style.dataset.livePart = id;
    style.dataset.order = order;
    const later = [...document.querySelectorAll("style[data-live-part]")].find((other) => Number(other.dataset.order) > order);
    if (later) later.before(style);
    else document.head.append(style);
  }
  if (style.textContent !== css) style.textContent = css;
}

/* A dialog inside of one that is closed would never be seen, so a part with several of them gets a plain box. */
function asBox(root) {
  const box = document.createElement("div");
  box.className = root.className;
  box.dataset.part = root.dataset.part;
  box.style.display = "contents";
  root.replaceWith(box);
  return box;
}

function putPart({ id, html, whole }) {
  let root = rootOf(id);
  if (!root) return;
  if (root.localName === "dialog" && /<dialog\b/i.test(html)) root = asBox(root);
  if (html) root.classList.remove("live-waiting");
  root.classList.toggle("live-writing", !whole);
  if (window.fill) window.fill(root, html);
  else root.innerHTML = html;
}

const ran = new Set();

function run({ id, code }) {
  if (ran.has(id)) return;
  ran.add(id);
  const script = document.createElement("script");
  script.textContent = `${code}\n//# sourceURL=${id}.js`;
  document.body.append(script);
  rootOf(id)?.classList.remove("live-writing");
}

function renewStyles() {
  for (const link of document.querySelectorAll('link[rel="stylesheet"]')) {
    const address = new URL(link.href);
    if (address.origin !== location.origin) continue;
    address.searchParams.set("v", Date.now());
    const next = link.cloneNode();
    next.href = address;
    next.onload = () => link.remove();
    link.after(next);
  }
}

function renewPicture({ id }) {
  if (!find(".plan").hidden) {
    const photo = Object.assign(document.createElement("img"), { src: `images/${id}.jpg`, alt: "" });
    find(".photos").append(photo);
  }
  for (const image of document.querySelectorAll(`img[src*="images/${id}.jpg"]`)) image.src = `images/${id}.jpg?v=${Date.now()}`;
}

let isLeaving = false;
let isWaiting = false;
let touchedAt = 0;
for (const kind of ["pointerdown", "keydown", "wheel"]) {
  addEventListener(kind, () => (touchedAt = Date.now()), { capture: true, passive: true });
}

/* Somebody who has a panel open, is in a field with something in it, or has done something just now. */
function isBusy() {
  const field = document.activeElement;
  return Date.now() - touchedAt < 2500 || Boolean(document.querySelector("dialog[open]"))
    || Boolean(field?.matches("input, textarea") && field.value);
}

/* What Jarvis puts right by itself waits up to a minute for a good moment. What the owner has asked for doesn't. */
function loadAgain({ is_patient }) {
  if (!is_patient) return load();
  if (isWaiting) return;
  const until = Date.now() + 60000;
  isWaiting = true;
  (function look() {
    if (Date.now() < until && isBusy()) setTimeout(look, 600);
    else load();
  })();
}

function load() {
  isLeaving = true;
  kept("scroll", { hash: location.hash, top: scrollY });
  location.reload();
}

/* Goes to a part that is new or different, once, unless it can be seen already. */
function visit({ part, at }) {
  const root = rootOf(part);
  if (kept("visited") === at || !root) return;
  kept("visited", at);
  const page = root.closest("[data-path]");
  if (page && !root.offsetParent && !page.dataset.path.includes(":")) location.hash = `#${page.dataset.path}`;
  setTimeout(() => {
    const place = root.getBoundingClientRect();
    if (place.height && (place.bottom < 80 || place.top > innerHeight - 120)) root.scrollIntoView({ behavior: "smooth" });
  }, 350);
}

const actions = {
  plan: showPlan,
  phase: showPhase,
  css: putStyle,
  html: putPart,
  script: run,
  icons: ({ css }) => putStyle({ id: "icons", css, order: -1 }),
  styles: renewStyles,
  picture: renewPicture,
  reload: loadAgain,
  visit,
};

function listen() {
  markWaiting();
  const before = kept("scroll", null);
  if (before && before.hash === location.hash && before.top) {
    let tries = 0;
    const back = () => {
      scrollTo({ top: before.top, behavior: "instant" });
      if (scrollY < before.top - 4 && tries++ < 12) setTimeout(back, 80);
    };
    back();
  }
  const stream = new EventSource(`${base}_live?seen=${encodeURIComponent(own?.dataset.seen || "")}`);
  let wasLost = false;
  stream.onmessage = ({ data }) => {
    if (isLeaving) return;
    const event = JSON.parse(data);
    try {
      actions[event.kind]?.(event);
    } catch (error) {
      plainError.call(console, error);
    }
  };
  stream.onerror = () => (wasLost = true);
  stream.onopen = () => {
    if (wasLost) load();
  };
  addEventListener("pagehide", () => stream.close());
}

if (document.readyState === "loading") addEventListener("DOMContentLoaded", () => setTimeout(listen));
else setTimeout(listen);
})();
