/* Measures a page the way a designer with a ruler would: its blocks from top to bottom, and in each the columns, sizes,
   spaces, colours, corners and letters. This runs only in the hidden browser, on the site that a new one should look like
   and on the new one, so that the two can be compared. It changes nothing at the site itself. */
window.jarvisStudy = (() => {
"use strict";
const MOST_BLOCKS = 22, MOST_PICTURES = 60;
const box = (element) => element.getBoundingClientRect();
const px = (value) => Math.round(parseFloat(value) || 0);
const cut = (text, length) => {
  const one = (text || "").replace(/\s+/g, " ").trim();
  return one.length > length ? `${one.slice(0, length)}…` : one;
};
const isSeen = (element) => {
  if (!element.checkVisibility?.({ opacityProperty: true, visibilityProperty: true })) return false;
  const { width, height } = box(element);
  return width > 1 && height > 1;
};
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/* ---- colours ---- */

const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
const known = new Map();
/* "#e23744", with its share behind it when one can see through it, or "" for nothing. */
function hex(colour) {
  if (!known.has(colour)) {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = "#000";
    canvas.fillStyle = colour;
    canvas.fillRect(0, 0, 1, 1);
    const [red, green, blue, alpha] = canvas.getImageData(0, 0, 1, 1).data;
    const text = `#${[red, green, blue].map((value) => value.toString(16).padStart(2, "0")).join("")}`;
    known.set(colour, alpha < 8 ? "" : alpha < 250 ? `${text} at ${Math.round(alpha / 2.55)}%` : text);
  }
  return known.get(colour);
}

function ground(element) {
  const style = getComputedStyle(element);
  if (/gradient/.test(style.backgroundImage)) return "gradient";
  if (style.backgroundImage !== "none") return "picture";
  return hex(style.backgroundColor);
}

function behind(element) {
  for (let now = element; now; now = now.parentElement) {
    const found = ground(now);
    if (found) return found;
  }
  return "#ffffff";
}

/* ---- one thing in a few words ---- */

const family = (style) => cut(style.fontFamily.split(",")[0].replace(/["']/g, ""), 40);
function letters(element) {
  const style = getComputedStyle(element);
  const more = [
    style.letterSpacing !== "normal" && px(parseFloat(style.letterSpacing) * 10) ? `spacing ${style.letterSpacing}` : "",
    style.textTransform !== "none" ? style.textTransform : "",
    style.textAlign === "center" ? "centred" : "",
  ].filter(Boolean).join(" ");
  return `${px(style.fontSize)}/${px(style.lineHeight) || "normal"}px ${style.fontWeight} ${family(style)} ${hex(style.color)}${more ? ` ${more}` : ""}`;
}

function shape(element) {
  const style = getComputedStyle(element);
  const { width, height } = box(element);
  const border = px(style.borderTopWidth) && hex(style.borderTopColor) ? `border ${px(style.borderTopWidth)}px ${hex(style.borderTopColor)}` : "";
  const below = !border && px(style.borderBottomWidth) && hex(style.borderBottomColor) ? `line below ${hex(style.borderBottomColor)}` : "";
  return [
    `${Math.round(width)}x${Math.round(height)}`,
    ground(element) ? `ground ${ground(element)}` : "",
    px(style.borderTopLeftRadius) ? `corners ${px(style.borderTopLeftRadius) >= height / 2 ? "round" : `${px(style.borderTopLeftRadius)}px`}` : "",
    border, below,
    style.boxShadow !== "none" ? `shadow ${cut(style.boxShadow, 70)}` : "",
  ].filter(Boolean).join(", ");
}

/* ---- the blocks of a page ---- */

function blocks() {
  const found = [];
  const wide = (element) => isSeen(element) && box(element).width >= innerWidth * 0.55 && box(element).height >= 36;
  /* A column at the side, or a narrow part in the middle. */
  const narrow = (element) => isSeen(element) && !wide(element) && box(element).width >= 160 && box(element).height >= 160;
  const isApart = (element) => ["fixed", "sticky"].includes(getComputedStyle(element).position);
  (function walk(element, depth) {
    const children = [...element.children].filter((child) => !child.matches("script, style, noscript, template"));
    const inside = children.filter(wide), aside = children.filter(narrow);
    const { height } = box(element);
    const isBody = element === document.body;
    const isWrapper = inside.length === 1 && box(inside[0]).height >= height * 0.85 && (!ground(element) || height > 900);
    const isStack = inside.length + aside.length > 1 && inside.length > 0 && (isBody || depth < 3 || height > 900) && height > 420;
    if (isBody || (depth < 14 && !element.matches("header, footer, form, ul, ol, table") && (isWrapper || isStack))) {
      inside.forEach((child) => walk(child, depth + (isWrapper ? 0 : 1)));
      found.push(...aside);
      if (inside.length || isBody) return;
    }
    found.push(element);
  })(document.body, 0);
  return found.filter((one) => box(one).height >= 36 || isApart(one))
    .sort((one, other) => box(one).top - box(other).top).slice(0, MOST_BLOCKS);
}

/* The largest group of like things in a block: cards, rows, tiles. */
function group(block) {
  let best = null;
  for (const parent of [block, ...block.querySelectorAll("*")]) {
    if (parent.closest("svg") || parent.children.length < 3) continue;
    const items = [...parent.children].filter(isSeen);
    if (items.length < 3) continue;
    const first = box(items[0]);
    const like = items.filter((item) => Math.abs(box(item).width - first.width) < 6 && Math.abs(box(item).height - first.height) < Math.max(40, first.height * 0.35));
    if (like.length < 3 || first.width < 60 || first.height < 40) continue;
    const area = like.length * first.width * first.height;
    if (!best || area > best.area) best = { area, items: like, parent };
  }
  if (!best) return "";
  const places = best.items.map(box);
  const row = places.filter((place) => Math.abs(place.top - places[0].top) < 12);
  const next = places.find((place) => place.top > places[0].bottom - 2);
  const sideways = best.parent.scrollWidth > best.parent.clientWidth + 8 || row.some((place) => place.right > innerWidth + 8);
  const item = best.items[0];
  const picture = [...item.querySelectorAll("img, picture, video")].filter(isSeen)[0];
  const texts = lettersIn(item, 4);
  return [
    `${best.items.length} like things, ${row.length} in a row`,
    row[1] ? `gap ${Math.round(row[1].left - row[0].right)}px across` : "",
    next ? `${Math.round(next.top - places[0].bottom)}px down` : "",
    sideways ? "scrolls sideways" : "",
    `each ${shape(item)}`,
    px(getComputedStyle(item).paddingLeft) ? `padding ${px(getComputedStyle(item).paddingTop)} ${px(getComputedStyle(item).paddingLeft)}` : "",
    picture ? `picture ${Math.round(box(picture).width)}x${Math.round(box(picture).height)} at its ${box(picture).top - box(item).top < box(item).height * 0.25 ? "top" : "side or foot"}` : "",
    texts.length ? `letters ${texts.join(" | ")}` : "",
  ].filter(Boolean).join("; ");
}

/* The kinds of letters in an element, largest first. */
function lettersIn(element, most) {
  const kinds = new Map();
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const { data, parentElement: holder } = walker.currentNode;
    if (!data.trim() || !holder || holder.closest("script, style, noscript, template") || !isSeen(holder)) continue;
    kinds.set(letters(holder), (kinds.get(letters(holder)) || 0) + data.trim().length);
  }
  return [...kinds].sort((one, other) => parseInt(other[0], 10) - parseInt(one[0], 10) || other[1] - one[1]).slice(0, most).map(([kind]) => kind);
}

function describe(block) {
  const place = box(block), style = getComputedStyle(block);
  const things = [...block.querySelectorAll("h1, h2, h3, h4, p, a, button, img, input, li")].filter(isSeen).map(box).filter((one) => one.left >= 0 && one.right <= innerWidth);
  const left = things.length ? Math.min(...things.map((one) => one.left)) : place.left;
  const right = things.length ? Math.max(...things.map((one) => one.right)) : place.right;
  const top = things.length ? Math.min(...things.map((one) => one.top)) : place.top;
  const controls = [];
  for (const one of block.querySelectorAll("button, [role=button], input:not([type=hidden]), select, a")) {
    if (!isSeen(one) || controls.length > 5) continue;
    if (one.localName === "a" && !ground(one) && !px(getComputedStyle(one).borderTopWidth)) continue;
    const kind = ["input", "select"].includes(one.localName) ? "field" : "button";
    const about = `${kind} ${shape(one)}, ${letters(one)}`;
    if (!controls.includes(about)) controls.push(about);
  }
  const large = [...block.querySelectorAll("img, video, canvas")].filter((one) => isSeen(one) && box(one).width > innerWidth * 0.3).slice(0, 2);
  const name = block.localName === "div" ? "" : `<${block.localName}> `;
  const column = place.width < innerWidth * 0.55 ? `a column ${Math.round(place.width)}px wide at ${Math.round(place.left)}px, ` : "";
  return [
    `${name}${column}from ${Math.round(place.top + scrollY)}px, ${Math.round(place.height)}px high, on ${behind(block)}`
      + `${["fixed", "sticky"].includes(style.position) ? ", stays on the screen" : ""}`
      + `; content from ${Math.round(left)} to ${Math.round(right)} of ${innerWidth}px, ${Math.max(0, Math.round(top - place.top))}px below its top`,
    group(block),
    large.length ? `large picture ${large.map((one) => `${Math.round(box(one).width)}x${Math.round(box(one).height)} at ${Math.round(box(one).left)}px`).join(", ")}` : "",
    `letters: ${lettersIn(block, 5).join(" | ") || "none"}`,
    controls.join("\n   "),
  ].filter(Boolean).join("\n   ");
}

function measure() {
  const areas = new Map(), fonts = new Map();
  for (const element of document.querySelectorAll("body, body *")) {
    if (element.closest("svg") || !isSeen(element)) continue;
    const { width, height } = box(element);
    const own = ground(element);
    if (own.startsWith("#")) areas.set(own, (areas.get(own) || 0) + width * Math.min(height, 4000));
    const text = [...element.childNodes].filter((node) => node.nodeType === 3).reduce((sum, node) => sum + node.data.trim().length, 0);
    if (text) fonts.set(family(getComputedStyle(element)), (fonts.get(family(getComputedStyle(element))) || 0) + text);
  }
  const most = (map, count) => [...map].sort((one, other) => other[1] - one[1]).slice(0, count).map(([name]) => name).join(", ");
  const lines = blocks().map((block, at) => `${at + 1}. ${describe(block)}`);
  return [
    `Window ${innerWidth}px wide, page ${document.documentElement.scrollHeight}px high, ground ${behind(document.body)}`,
    `Colours of areas, largest first: ${most(areas, 10)}`,
    `Typefaces, most used first: ${most(fonts, 4)}`,
    ...lines,
  ].join("\n");
}

/* ---- arriving, and where to go next ---- */

/* Scrolls once through the page, so that what loads late is there, and waits until it is quiet. */
async function settle(seconds) {
  const end = Date.now() + seconds * 1000;
  document.documentElement.style.scrollBehavior = "auto";
  for (let top = 0; top < Math.min(document.documentElement.scrollHeight, 6400) && Date.now() < end; top += innerHeight * 0.8) {
    scrollTo(0, top);
    await wait(110);
  }
  scrollTo(0, 0);
  let before = -1;
  while (Date.now() < end) {
    const now = document.documentElement.scrollHeight + document.images.length;
    const isLoading = [...document.images].some((image) => !image.complete && box(image).top < 6400);
    if (now === before && !isLoading) break;
    before = now;
    await wait(300);
  }
  await document.fonts?.ready;
}

/* A question about cookies would cover the picture. It isn't answered, only left out of what Jarvis sees. What covers the
   whole page and can be closed is closed, the way every visitor may. A sign-in without such a button stays. */
async function uncover() {
  for (const element of document.querySelectorAll("body *")) {
    if (!["fixed", "sticky"].includes(getComputedStyle(element).position) || !isSeen(element)) continue;
    if (/\bcookies?\b|\bconsent\b/i.test(cut(element.innerText, 600)) && !element.matches("header, nav")) element.style.setProperty("display", "none", "important");
  }
  for (const element of document.querySelectorAll("body *")) {
    const { width, height } = box(element);
    if (getComputedStyle(element).position !== "fixed" || !isSeen(element) || width < innerWidth * 0.9 || height < innerHeight * 0.9) continue;
    const close = [...element.querySelectorAll("button, [role=button], span, div, a:not([href])")].find((one) => isSeen(one)
      && (/^(close|dismiss)\b/i.test(one.getAttribute("aria-label") || "") || /^([✕✖×╳]|close|not now|no,? thanks|maybe later)$/i.test((one.textContent || "").trim())));
    if (!close) continue;
    close.click();
    await wait(500);
    break;
  }
}

/* Pages of other kinds on the same site: of several addresses with the same pattern, such as those of products, one. */
function links(most) {
  const kinds = new Map();
  const here = location.pathname.replace(/\/$/, "");
  for (const link of document.querySelectorAll("a[href]")) {
    let to;
    try { to = new URL(link.href); } catch { continue; }
    const path = to.pathname.replace(/\/$/, "");
    if (to.origin !== location.origin || !path || path === here || !isSeen(link) || link.closest("footer")) continue;
    if (/log-?(in|out)|sign-?(in|up|out)|account|cart|checkout|register|delete|remove|unsubscribe|download|privacy|terms|\.\w{2,4}$/i.test(path)) continue;
    const steps = path.split("/").filter(Boolean);
    const kind = `${steps.length}:${steps.length > 1 ? steps[0] : "*"}`;
    const now = kinds.get(kind) || { address: to.origin + to.pathname, count: 0, size: 0 };
    now.count += 1;
    now.size = Math.max(now.size, box(link).width * box(link).height);
    kinds.set(kind, now);
  }
  return [...kinds.values()].sort((one, other) => other.count * Math.sqrt(other.size) - one.count * Math.sqrt(one.size)).slice(0, most).map((one) => one.address);
}

/* ---- the owner's own site: its words and pictures ---- */

const words = (most) => (document.body.innerText || "").replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim().slice(0, most);
const pictures = () => [...document.images].filter((image) => isSeen(image) && /^https?:/.test(image.currentSrc))
  .map((image) => [image.currentSrc, cut(image.alt, 120)]).slice(0, MOST_PICTURES);
/* Where the logo stands: the first picture in the head of the page. */
function logo() {
  const heads = document.querySelectorAll('header, [role="banner"], nav');
  for (const head of [...heads, document.body]) {
    const found = [...head.querySelectorAll('a img, a svg, [class*="logo" i]')].find((one) => {
      const place = box(one);
      return isSeen(one) && place.top < 160 && place.left >= 0 && place.width >= 24 && place.width <= 420 && place.height >= 14 && place.height <= 160;
    });
    if (found) {
      const { left, top, width, height } = box(found);
      return { x: left, y: top + scrollY, width, height };
    }
  }
  return null;
}

return { settle, uncover, measure, links, words, pictures, logo };
})();
