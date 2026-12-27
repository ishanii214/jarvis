/* What Jarvis looks for in a site that it has built. This runs only in the hidden browser, never at the owner's or in the
   files of the site. */
window.jarvisCheck = (() => {
"use strict";
const MOST = 5;
const cut = (text, length = 46) => {
  const one = (text || "").replace(/\s+/g, " ").trim();
  return one.length > length ? `${one.slice(0, length)}…` : one;
};
const partOf = (element) => element.closest?.("[data-part]")?.dataset.part || "";
const box = (element) => element.getBoundingClientRect();
const isSeen = (element) => {
  if (!element.checkVisibility?.({ opacityProperty: true, visibilityProperty: true })) return false;
  const { width, height } = box(element);
  return width > 1 && height > 1;
};
const nameOf = (element) => {
  const kind = element.id ? `#${element.id}` : [...element.classList].slice(0, 2).map((name) => `.${name}`).join("");
  const text = cut(element.innerText || element.getAttribute("aria-label") || element.getAttribute("alt") || "");
  return `<${element.localName}${kind}>${text ? ` "${text}"` : ""}`;
};
const labelOf = (field) => {
  const said = field.getAttribute("aria-label") || [...(field.labels || [])].map((label) => label.innerText).join(" ");
  return `${said} ${field.placeholder || ""} ${field.name || ""}`.replace(/\s+/g, " ").trim();
};

/* ---- colours ---- */

const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
const known = new Map();
function rgba(colour) {
  if (!known.has(colour)) {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = "#000";
    canvas.fillStyle = colour;
    canvas.fillRect(0, 0, 1, 1);
    const [red, green, blue, alpha] = canvas.getImageData(0, 0, 1, 1).data;
    known.set(colour, [red, green, blue, alpha / 255]);
  }
  return known.get(colour);
}
const over = (top, under) => [0, 1, 2].map((at) => top[at] * top[3] + under[at] * (1 - top[3])).concat(1);
const light = ([red, green, blue]) => {
  const [r, g, b] = [red, green, blue].map((value) => {
    const share = value / 255;
    return share <= 0.04045 ? share / 12.92 : ((share + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (one, other) => {
  const [high, low] = [light(one), light(other)].sort((a, b) => b - a);
  return (high + 0.05) / (low + 0.05);
};

const isBehind = (other, element) => {
  if (other.matches("img, picture, video, canvas")) return true;
  if (!["absolute", "fixed"].includes(getComputedStyle(other).position)) return false;
  const [there, here] = [box(other), box(element)];
  return there.left <= here.left + 2 && there.right >= here.right - 2 && there.top <= here.top + 2 && there.bottom >= here.bottom - 2;
};

/* The plain colour behind an element, or null where a picture or a gradient lies behind it. */
function ground(element) {
  const layers = [];
  for (let now = element; now; now = now.parentElement) {
    const style = getComputedStyle(now);
    if (style.backgroundImage !== "none" || style.backdropFilter !== "none") return null;
    const colour = rgba(style.backgroundColor);
    if (colour[3] > 0) layers.push(colour);
    if (colour[3] > 0.98) break;
    if (["absolute", "fixed", "sticky"].includes(style.position) && now !== document.body && colour[3] < 0.98) return null;
    if ([...(now.parentElement?.children || [])].some((other) => other !== now && isBehind(other, element))) return null;
  }
  return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1]);
}

/* ---- one page as it is shown now ---- */

function texts() {
  const found = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const element = node.parentElement;
    if (node.data.trim() && element && !element.closest("script, style, noscript, template, jarvis-live") && isSeen(element)) {
      found.push([element, node.data.trim(), node]);
    }
  }
  return found;
}

function holds(element) {
  for (let now = element.parentElement; now && now !== document.body; now = now.parentElement) {
    if (getComputedStyle(now).overflowX !== "visible") return true;
  }
  return false;
}

const isRoute = (address) => {
  const path = address.slice(1).split("?")[0].split("/").filter(Boolean);
  return [...document.querySelectorAll("[data-path]")].some((page) => {
    const steps = page.dataset.path.split("/").filter(Boolean);
    return page.dataset.page !== "missing" && steps.length === path.length && steps.every((step, at) => step[0] === ":" || step === path[at]);
  });
};

function inspect(isPhone) {
  const problems = [];
  const add = (element, text) => problems.push({ part: element ? partOf(element) : "", text });
  const some = (list, tell) => list.slice(0, MOST).forEach(tell);
  const all = [...document.body.querySelectorAll("*")].filter((element) => !element.closest("jarvis-live, svg *") && isSeen(element));

  if (document.documentElement.scrollWidth > innerWidth + 1) {
    const out = all.filter((element) => {
      const { right, left } = box(element);
      return (right > innerWidth + 1 || left < -1) && !holds(element) && getComputedStyle(element).position !== "fixed";
    });
    const outer = out.filter((element) => !out.includes(element.parentElement));
    some(outer, (element) => add(element, `${nameOf(element)} is wider than the screen (reaches ${Math.round(box(element).right)} of ${innerWidth} px), so the page scrolls sideways`));
    if (!outer.length) add(null, "The page can be scrolled sideways");
  }
  const said = texts();
  some(said.filter(([, text]) => /\bundefined\b|\bNaN\b|\[object |Invalid Date|\$\{|\{\{|lorem ipsum/i.test(text)), ([element, text]) => add(element, `Shows "${cut(text)}"`));
  const atEdge = said.filter(([element, , node]) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    const { left, right, width } = range.getBoundingClientRect();
    return width > 4 && (left < 6 || right > innerWidth - 4) && !holds(element) && getComputedStyle(element).position !== "fixed";
  });
  some(atEdge, ([element]) => add(element, `${nameOf(element)} touches the edge of the window; it belongs in a .wrap`));
  const pale = new Map();
  for (const [element] of said) {
    const style = getComputedStyle(element);
    if (element.closest(":disabled, [aria-disabled=true]") || pale.has(element)) continue;
    const behind = ground(element);
    if (!behind) continue;
    const ratio = contrast(over(rgba(style.color), behind), behind);
    const least = parseFloat(style.fontSize) >= 24 ? 2.6 : 3.4;
    if (ratio < least) pale.set(element, ratio);
  }
  some([...pale], ([element, ratio]) => add(element, `${nameOf(element)} is hard to read: contrast only ${ratio.toFixed(1)}`));
  some(said.filter(([element]) => parseFloat(getComputedStyle(element).fontSize) < 11.5), ([element]) => add(element, `${nameOf(element)} has very small letters (${getComputedStyle(element).fontSize})`));
  some(all.filter((element) => element.matches("h1, h2, h3, button, .btn, .badge, .chip") && element.scrollWidth > element.clientWidth + 3
    && getComputedStyle(element).overflowX !== "visible" && getComputedStyle(element).textOverflow !== "ellipsis"), (element) => add(element, `${nameOf(element)} is cut off`));

  for (const image of all.filter((element) => element.localName === "img")) {
    if (image.complete && !image.naturalWidth) add(image, `The picture ${cut(image.getAttribute("src"), 60)} doesn't exist`);
    if (!image.hasAttribute("alt")) add(image, `The picture ${cut(image.getAttribute("src"), 60)} has no alt text`);
  }
  for (const link of all.filter((element) => element.localName === "a")) {
    const address = link.getAttribute("href");
    if (!address || address === "#" || address.startsWith("javascript:")) add(link, `The link ${nameOf(link)} leads nowhere`);
    else if (address === "#top") continue;
    else if (address.startsWith("#/") ? !isRoute(address) : address[0] === "#" && address.length > 1 && !document.getElementById(decodeURIComponent(address.slice(1)))) {
      add(link, `The link ${nameOf(link)} leads to ${address}, which doesn't exist`);
    }
  }
  some(all.filter((element) => element.matches("button, a") && !element.innerText.trim() && !element.getAttribute("aria-label") && !element.title && !element.querySelector("img[alt]:not([alt=''])")), (element) => add(element, `${nameOf(element)} has no name for screen readers`));
  some(all.filter((element) => element.matches("input:not([type=hidden]), select, textarea") && !labelOf(element)), (element) => add(element, `${nameOf(element)} has no label`));
  if (isPhone) {
    some(all.filter((element) => element.matches("button, .btn, input:not([type=checkbox], [type=radio]), select") && !element.closest("p") && box(element).height < 32 && box(element).width > 8), (element) => add(element, `${nameOf(element)} is only ${Math.round(box(element).height)} px high on a phone`));
  }
  const page = document.querySelector("[data-page]:not([hidden])");
  if (!page) add(null, "No page is shown");
  else {
    const titles = [...document.querySelectorAll("h1")].filter(isSeen);
    if (titles.length !== 1) problems.push({ part: titles[1] ? partOf(titles[1]) : page.querySelector("[data-part]")?.dataset.part || "", text: `The page has ${titles.length} visible h1, it should be one` });
    for (const part of page.querySelectorAll("[data-part]")) {
      if (part.localName !== "dialog" && !part.innerText.trim() && !part.querySelector("img, svg, canvas")) problems.push({ part: part.dataset.part, text: "Nothing is to be seen of this part" });
    }
    if (page.innerText.trim().length < 40) add(null, "The page is almost empty");
  }
  return problems.filter((one, at) => problems.findIndex((other) => other.text === one.text) === at);
}

/* Everything that is loaded late or comes in when one scrolls to it, at once. */
async function settle() {
  for (const image of document.querySelectorAll("img[loading=lazy]")) image.loading = "eager";
  await document.fonts.ready;
  await Promise.race([
    Promise.all([...document.images].filter((image) => !image.complete).map((image) => new Promise((done) => (image.onload = image.onerror = done)))),
    new Promise((done) => setTimeout(done, 4000)),
  ]);
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
}

/* Real addresses for each path of the plan, taken from the links that are in the page. */
function addresses() {
  const links = [...document.querySelectorAll('a[href^="#/"]')].map((link) => link.getAttribute("href"));
  const found = {};
  for (const page of document.querySelectorAll("[data-path]")) {
    const steps = page.dataset.path.split("/").filter(Boolean);
    if (!steps.some((step) => step[0] === ":")) found[page.dataset.page] = `#${page.dataset.path}`;
    else {
      const link = links.find((address) => {
        const path = address.slice(1).split("?")[0].split("/").filter(Boolean);
        return path.length === steps.length && steps.every((step, at) => step[0] === ":" || step === path[at]);
      });
      if (link) found[page.dataset.page] = link;
    }
  }
  delete found.missing;
  return found;
}

/* ---- using it like a visitor ---- */

const plain = (text) => (text || "").toLowerCase().replace(/\s+/g, " ").trim();
const layer = () => [...document.querySelectorAll("dialog[open]")].pop() || document.body;
const SELECTORS = {
  click: "button, a, summary, label, [role=button], [role=tab], [role=option], [data-open], input[type=submit], input[type=checkbox], input[type=radio], option",
  type: "input:not([type=hidden], [type=checkbox], [type=radio], [type=submit]), textarea",
  choose: "select, label, button, [role=option], input[type=checkbox], input[type=radio]",
};

/* What a visitor would take for the thing with this label, the best first. */
function targets(kind, label) {
  const wanted = plain(label);
  const rate = (element) => {
    const names = kind === "type" || element.localName === "select" ? [labelOf(element)] : [element.innerText || element.textContent, element.getAttribute("aria-label"), element.value, element.title];
    let best = 0;
    for (const name of names.map(plain)) {
      if (!name) continue;
      if (name === wanted) best = Math.max(best, 4);
      else if (name.startsWith(wanted)) best = Math.max(best, 3);
      else if (name.includes(wanted)) best = Math.max(best, 2 - Math.min(name.length / 400, 0.9));
      else if (kind === "type" && wanted.split(" ").some((word) => word.length > 3 && name.includes(word))) best = Math.max(best, 0.5);
    }
    return best;
  };
  const rated = [];
  for (const element of layer().querySelectorAll(SELECTORS[kind])) {
    const seen = isSeen(element) || (element.closest("label") && isSeen(element.closest("label")));
    const rating = seen && !element.disabled ? rate(element) : 0;
    if (rating) rated.push([element, rating]);
  }
  return rated.sort((one, other) => other[1] - one[1]).map(([element]) => element);
}

function place(element) {
  element.scrollIntoView({ block: "center", behavior: "instant" });
  const { left, top, width, height } = box(element);
  const [x, y] = [left + width / 2, top + height / 2];
  const there = document.elementFromPoint(x, y);
  const isFree = there && (element.contains(there) || there.contains(element) || there.closest("label")?.control === element);
  return { x, y, covered: isFree || !there ? "" : nameOf(there), part: partOf(element) };
}

/* The first of these that isn't covered by something else, or the best one if all of them are. */
function free(elements) {
  for (const element of elements.slice(0, 4)) {
    const found = place(element);
    if (!found.covered) return [element, found];
  }
  return [elements[0], place(elements[0])];
}

function choose(label, value) {
  const [field] = targets("choose", label);
  if (field?.localName === "select") {
    const option = [...field.options].find((one) => plain(one.text) === plain(value)) || [...field.options].find((one) => plain(one.text).includes(plain(value)));
    if (!option) return { missing: `The list "${label}" has no entry "${value}"`, part: partOf(field) };
    field.value = option.value;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
    return { part: partOf(field) };
  }
  const others = targets("choose", value || label);
  return others.length ? free(others)[1] : { missing: `There is nothing to choose with the label "${value || label}"` };
}

function find(kind, label) {
  const there = targets(kind, label);
  if (!there.length) {
    const hidden = [...document.querySelectorAll("dialog[open]")].find((dialog) => !isSeen(dialog));
    if (hidden) return { missing: `${nameOf(hidden)} is open, but it can't be seen`, part: partOf(hidden) };
    return { missing: `${kind === "type" ? "There is no field" : "There is nothing to click"} with the label "${label}"` };
  }
  const [element, found] = free(there);
  if (kind === "type") {
    element.focus();
    element.select?.();
  }
  return found;
}

const sees = (text) => {
  const wanted = plain(text);
  const seen = [document.body, ...document.querySelectorAll("dialog[open], [popover]")].map((element) => plain(element.innerText)).join(" ");
  const inFields = [...document.querySelectorAll("input, textarea")].filter(isSeen).map((field) => plain(field.value)).join(" ");
  return seen.includes(wanted) || inFields.includes(wanted);
};

/* Where the visitor is now: the page, and the dialog above it. */
const now = () => ({
  page: document.querySelector("[data-page]:not([hidden])")?.dataset.page || "",
  dialog: [...document.querySelectorAll("dialog[open]")].pop()?.id || "",
});

/* ---- does every button do something? ---- */

const done = new Set();

async function press(most) {
  const problems = [];
  const start = location.hash;
  const pause = (ms) => new Promise((go) => setTimeout(go, ms));
  const buttons = () => [...layer().querySelectorAll("button:not(:disabled), summary, [role=button]")].filter((element) => isSeen(element) && !element.closest("jarvis-live"));
  const kindOf = (element) => `${partOf(element)} ${element.className} ${element.hasAttribute("data-key") ? "" : cut(element.innerText, 24).replace(/\d+/g, "0")}`;
  for (let count = 0; count < most; count++) {
    const button = buttons().find((element) => !done.has(kindOf(element)));
    if (!button) break;
    done.add(kindOf(button));
    const what = nameOf(button);
    const part = partOf(button);
    let changes = 0;
    const watcher = new MutationObserver((list) => (changes += list.length));
    watcher.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
    const before = [location.hash, scrollY, document.activeElement, ...[...document.querySelectorAll(".rail, [data-scroll]")].map((rail) => rail.scrollLeft)];
    button.focus({ preventScroll: true });
    const focused = document.activeElement;
    changes = 0;
    button.click();
    await pause(90);
    const after = [location.hash, scrollY, document.activeElement === focused ? before[2] : document.activeElement, ...[...document.querySelectorAll(".rail, [data-scroll]")].map((rail) => rail.scrollLeft)];
    const unseen = [...document.querySelectorAll("dialog[open]")].find((dialog) => !isSeen(dialog));
    if (unseen) problems.push({ part, text: `The button ${what} opens ${nameOf(unseen)}, but it can't be seen` });
    if (!changes && !watcher.takeRecords().length && before.every((value, at) => value === after[at])) {
      await pause(260);
      if (!changes && scrollY === before[1]) problems.push({ part, text: `The button ${what} does nothing that can be seen` });
    }
    watcher.disconnect();
    document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
    if (location.hash !== start) {
      location.hash = start || "#/";
      await pause(120);
    }
  }
  return problems.slice(0, 12);
}

return { inspect, settle, addresses, find, choose, sees, press, now };
})();
