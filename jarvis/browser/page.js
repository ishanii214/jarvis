// Reads a page and helps to use it. It runs in a world of its own: it sees the page, and the page doesn't see it.
(() => {
  "use strict";
  if (globalThis.jarvis) return;

  const LONGEST_TEXT = 20000, LONGEST_NAME = 600, MOST_CONTROLS = 4000, LONGEST_ROW = 400;
  const SMALLEST_FRAME = [100, 50], SMALLEST_PICTURE = 40;
  const VISIBLE = 1, SEARCH = 2, PASSWORD = 4, ONE_LINE = 8;
  const LEFT_OUT = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "META", "LINK", "BASE", "TITLE", "OBJECT", "EMBED", "PARAM", "SOURCE", "TRACK", "COLGROUP"]);
  const KINDS = {
    button: "button", link: "link", checkbox: "tick box", radio: "option", switch: "switch", tab: "tab",
    menuitem: "menu item", menuitemcheckbox: "menu item", menuitemradio: "menu item", option: "entry", treeitem: "entry",
    textbox: "field", searchbox: "field", combobox: "box", slider: "slider", spinbutton: "field", heading: "heading",
    img: "picture", image: "picture", dialog: "dialog", alertdialog: "dialog",
    list: "list", listbox: "list", tree: "list", grid: "list", treegrid: "list", table: "list", menu: "list", feed: "list",
  };
  // They are worth a line only when they have a name.
  const PARTS = new Set(["region", "navigation", "main", "form", "search", "complementary", "banner", "contentinfo", "group", "toolbar", "tablist", "tabpanel", "radiogroup", "menubar", "article", "alert", "status", "log", "figure", "application"]);
  // They are entries only when they can be pressed.
  const ROWS = new Set(["listitem", "row", "gridcell", "cell", "article"]);
  const ROLE_OF = {
    BUTTON: "button", SUMMARY: "button", TEXTAREA: "textbox", H1: "heading", H2: "heading", H3: "heading", H4: "heading", H5: "heading", H6: "heading",
    IMG: "img", DIALOG: "dialog", UL: "list", OL: "list", TABLE: "table", MENU: "list", NAV: "navigation", MAIN: "main", ASIDE: "complementary",
    HEADER: "banner", FOOTER: "contentinfo", FORM: "form", FIELDSET: "group", SECTION: "region", ARTICLE: "article", FIGURE: "figure", OUTPUT: "status",
  };
  const OF_INPUT = {
    checkbox: "tick box", radio: "option", range: "slider", button: "button", submit: "button", reset: "button", image: "button", file: "file",
  };
  const PRESSABLE = new Set(["button", "link", "tick box", "option", "switch", "tab", "menu item", "entry"]);
  const INLINE = /^(?:inline|contents|ruby)/;
  const INSIDE = "a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=true],[contenteditable=''],[role=button],[role=link],[role=checkbox],[role=switch],[role=textbox],[role=menuitem],[role=tab]";

  const numbers = new WeakMap(), nodes = new Map(), id = Math.random().toString(36).slice(2) + Date.now().toString(36);
  let last = 0, changed = performance.now();

  function numberOf(node) {
    let number = numbers.get(node);
    if (!number) {
      number = ++last;
      numbers.set(node, number);
      nodes.set(number, new WeakRef(node));
    }
    return number;
  }

  function nodeOf(number) {
    const node = nodes.get(number)?.deref();
    return node?.isConnected ? node : null;
  }

  const tidy = (text) => (text || "").replace(/\s+/g, " ").trim();
  const cut = (text, most) => (text.length > most ? text.slice(0, most) + "…" : text);

  function childrenOf(element) {
    if (element.shadowRoot) return element.shadowRoot.childNodes;
    if (element.tagName === "SLOT") {
      const given = element.assignedNodes({flatten: true});
      return given.length ? given : element.childNodes;
    }
    return element.childNodes;
  }

  function lies(inner, outer) {
    for (let node = inner; node; node = node.parentNode || node.host) if (node === outer) return true;
    return false;
  }

  function roleOf(element) {
    const given = (element.getAttribute("role") || "").toLowerCase().split(/\s+/)[0];
    if (given && given !== "none" && given !== "presentation" && given !== "generic") return given;
    if (element.tagName === "A") return element.hasAttribute("href") ? "link" : "";
    if (given) return "";
    return ROLE_OF[element.tagName] || "";
  }

  const isEditor = (element) => element.isContentEditable && !element.parentElement?.isContentEditable;

  function kindOf(element, role) {
    if (element.tagName === "INPUT") {
      if (element.type === "hidden") return "";
      if (role === "switch" || role === "checkbox" || role === "radio") return KINDS[role];
      return OF_INPUT[element.type] || "field";
    }
    if (element.tagName === "SELECT") return "box";
    if (element.tagName === "TEXTAREA" || isEditor(element)) return "field";
    return KINDS[role] || "";
  }

  // The names of things, about as a screen reader would say them

  function textsOf(element) {
    const text = tidy(element.innerText ?? element.textContent);
    if (text) return text;
    const inner = [...element.querySelectorAll("img[alt],[aria-label],svg title,[data-icon]")];
    const said = inner.map((one) => tidy(one.getAttribute("alt") || one.getAttribute("aria-label") || (one.tagName === "title" ? one.textContent : "") || one.getAttribute("data-icon")));
    return tidy([...new Set(said.filter(Boolean))].join(" "));
  }

  function textAround(label, field) {
    // A field often stands inside its label. What it holds isn't part of its name.
    if (!label.contains(field)) return label.innerText || label.textContent;
    const texts = document.createTreeWalker(label, NodeFilter.SHOW_TEXT), said = [];
    while (texts.nextNode()) if (!field.contains(texts.currentNode)) said.push(texts.currentNode.data);
    return said.join(" ");
  }

  function labelled(element) {
    const ids = (element.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    const root = element.getRootNode();
    const texts = ids.map((id) => root.getElementById?.(id)).filter(Boolean).map((one) => tidy(one.getAttribute("aria-label") || one.textContent));
    return tidy(texts.join(" ")) || tidy(element.getAttribute("aria-label"));
  }

  function nameOf(element, kind) {
    const given = labelled(element);
    if (given) return given;
    if (element.labels?.length) {
      const said = tidy([...element.labels].map((label) => textAround(label, element)).join(" "));
      if (said) return said;
    }
    if (kind === "field" || kind === "box" || kind === "slider" || kind === "file") {
      return tidy(element.getAttribute("placeholder") || element.getAttribute("aria-placeholder") || element.title || before(element) || element.name);
    }
    if (element.tagName === "INPUT") return tidy(element.value || element.alt || element.title || (kind === "button" ? element.type : ""));
    if (kind === "picture") return tidy(element.getAttribute("alt") || element.title);
    if (kind === "list" || kind === "part" || kind === "dialog") return tidy(element.title);
    return textsOf(element) || tidy(element.title || element.getAttribute("data-tooltip") || element.getAttribute("data-testid"));
  }

  function before(element) {
    // Many forms put the question into a text in front of the field without saying that the two belong together.
    for (let one = element, step = 0; one && step < 3; one = one.parentElement, step++) {
      let other = one.previousElementSibling;
      while (other && !tidy(other.textContent)) other = other.previousElementSibling;
      if (other && !other.querySelector(INSIDE)) {
        const text = tidy(other.innerText);
        if (text) return text.length <= 80 ? text : "";
      }
    }
    return "";
  }

  function valueOf(element, kind) {
    if (element.tagName === "SELECT") return [...element.selectedOptions].map((one) => tidy(one.text)).join(", ");
    if (kind === "slider") return tidy(element.getAttribute("aria-valuetext") || element.value || element.getAttribute("aria-valuenow"));
    if (kind !== "field" && kind !== "box") return "";
    if (element.type === "password") return element.value ? "(hidden)" : "";
    if (typeof element.value === "string") return cut(element.value, LONGEST_TEXT);
    if (kind === "box" && !element.isContentEditable) return cut(tidy(element.innerText), LONGEST_NAME);
    return cut((element.innerText || "").replace(/\u200b|\ufeff/g, "").replace(/\n+$/, ""), LONGEST_TEXT);
  }

  function statesOf(element, kind) {
    const has = (name, value = "true") => element.getAttribute(name) === value;
    const states = [];
    const current = element.getAttribute("aria-current");
    if (has("aria-selected") || has("aria-pressed") || (current && current !== "false")) states.push("selected");
    if (kind === "option" && (element.checked || has("aria-checked"))) states.push("selected");
    if (kind === "tick box" || kind === "switch" || (kind === "menu item" && element.hasAttribute("aria-checked"))) {
      const some = element.indeterminate || has("aria-checked", "mixed");
      const on = typeof element.checked === "boolean" ? element.checked : has("aria-checked");
      states.push(some ? "partly ticked" : on ? "ticked" : "not ticked");
    }
    const open = element.tagName === "SUMMARY" ? String(!!element.parentElement?.open) : element.getAttribute("aria-expanded");
    if (open === "true") states.push("open");
    if (open === "false" && kind !== "box" && kind !== "field") states.push("closed");
    if (element.matches(":disabled") || has("aria-disabled")) states.push("greyed out");
    if (kind === "field" || kind === "box") {
      if (element.required || has("aria-required")) states.push("must be filled in");
      if (has("aria-invalid")) states.push("not accepted");
      if (element.readOnly || has("aria-readonly")) states.push("can't be changed");
    }
    if (lies(focused(), element) && kind !== "list" && kind !== "part" && kind !== "dialog") states.push("cursor here");
    return states;
  }

  function focused() {
    let element = document.activeElement;
    while (element?.shadowRoot?.activeElement) element = element.shadowRoot.activeElement;
    return element === document.body ? null : element;
  }

  // Where things are

  function meet(a, b) {
    return [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
  }
  const hasRoom = (area) => area[2] - area[0] > 1 && area[3] - area[1] > 1;
  const sides = (box) => [box.left, box.top, box.right, box.bottom];

  function areaOf(element) {
    const box = element.getBoundingClientRect();
    if (box.width > 1 && box.height > 1) return sides(box);
    // What holds only floating things has no size of its own.
    for (const child of element.children || []) {
      const inner = child.getBoundingClientRect();
      if (inner.width > 1 && inner.height > 1) return sides(inner);
    }
    return sides(box);
  }

  function areaOfText(node) {
    const range = document.createRange();
    range.selectNodeContents(node);
    return sides(range.getBoundingClientRect());
  }

  function scrolls(element, style) {
    const down = /auto|scroll|overlay/.test(style.overflowY) && element.scrollHeight > element.clientHeight + 8;
    const aside = /auto|scroll|overlay/.test(style.overflowX) && element.scrollWidth > element.clientWidth + 8;
    return (down || aside) && element.clientHeight > 40 && element !== document.scrollingElement && element !== document.body;
  }

  // Reading

  function read() {
    const found = [], whole = [0, 0, innerWidth, innerHeight];
    let line = null, waiting = [];

    function add(control) {
      if (line) waiting.push(control);
      else found.push(control);
    }

    function flush() {
      const now = line, controls = waiting;
      line = null;
      waiting = [];
      if (!now) return;
      const text = tidy(now.text);
      const isWorthIt = now.hasOwn && text;
      if (isWorthIt) {
        found.push([numberOf(now.node), now.depth, "text", cut(text, LONGEST_TEXT), "", [], now.dialog, now.heading.number, now.isVisible ? VISIBLE : 0, ""]);
      }
      for (const control of controls) {
        if (isWorthIt) control[1] += 1;
        found.push(control);
      }
    }

    function say(text, node, around, isOwn) {
      if (!line) {
        const area = node.nodeType === Node.TEXT_NODE ? areaOfText(node) : areaOf(node);
        line = {text: "", node, depth: around.depth, dialog: around.dialog, heading: around.heading, isVisible: hasRoom(meet(area, around.clip)), hasOwn: false};
      }
      line.text += text;
      if (isOwn && /[\p{L}\p{N}₹$€£%]/u.test(text)) line.hasOwn = true;
    }

    function walk(node, around) {
      if (found.length > MOST_CONTROLS) return;
      if (node.nodeType === Node.TEXT_NODE) {
        if (!around.isTold && node.data.trim()) say(node.data, node, around, true);
        else if (line) line.text += " ";
        return;
      }
      if (node.nodeType === Node.ELEMENT_NODE) element(node, around);
    }

    function inside(node, around) {
      for (const child of childrenOf(node)) walk(child, around);
    }

    function element(node, around) {
      const tag = node.tagName;
      if (LEFT_OUT.has(tag) || node.getAttribute("aria-hidden") === "true" || node.inert) return;
      if (tag === "BR") {
        if (line) line.text += " ";
        return;
      }
      if (tag === "svg" || node instanceof SVGElement) return;
      const style = getComputedStyle(node);
      if (style.display === "none" || style.contentVisibility === "hidden") return;
      const isInline = INLINE.test(style.display) && style.position !== "absolute" && style.position !== "fixed" && style.float === "none";
      const isSeen = style.visibility === "visible";
      const role = roleOf(node);
      let kind = isSeen ? kindOf(node, role) : "";
      let element = node;
      if (tag === "LABEL") {
        const control = node.control;
        if (control && !control.checkVisibility()) kind = kindOf(control, roleOf(control));
        if (kind && control) element = control;
      }
      const isPointer = style.cursor === "pointer" && isSeen;
      const isRow = !kind && ROWS.has(role) && (isPointer || node.tabIndex >= 0 || node.hasAttribute("aria-selected"));
      if (isRow) kind = "entry";
      let isCard = false;
      if (!kind && isSeen && tag !== "LABEL" && !around.isPressed && (node.hasAttribute("onclick") || (isPointer && !around.isPointer))) {
        const length = node.textContent.length;
        isCard = !!node.querySelector(INSIDE);
        if (length <= (isCard ? 300 : LONGEST_NAME) && node !== document.body) kind = isCard ? "entry" : "button";
      }
      if (style.opacity === "0" && !kind) around = {...around, isTold: true};

      const isBlock = !isInline && !around.isInRow;
      if (isBlock) flush();
      else if (around.isInRow && !isInline && line) line.text += tag === "TD" || tag === "TH" ? " | " : " ";
      let area = null;
      let clip = around.clip;
      if (style.position === "fixed") clip = whole;
      if (style.overflowX !== "visible" || style.overflowY !== "visible") clip = meet(clip, sides(node.getBoundingClientRect()));
      let next = clip === around.clip ? around : {...around, clip};
      if (isPointer && !around.isPointer) next = {...next, isPointer: true};
      // The text of a label is the name of its field.
      if (tag === "LABEL" && node.control) next = {...next, isTold: true};

      const put = (kind, name, value, can, more = 0, states = null) => {
        area ??= areaOf(node);
        let flags = more | (hasRoom(meet(area, around.clip)) ? VISIBLE : 0);
        const control = [numberOf(node), around.depth, kind, cut(name, LONGEST_NAME), value, states ?? statesOf(element, kind), around.dialog, around.heading.number, flags, can];
        add(control);
        return control;
      };

      if (kind === "field") {
        const isOne = tag === "INPUT" || node.getAttribute("aria-multiline") === "false";
        const type = (node.type || "").toLowerCase();
        const isSearch = type === "search" || role === "searchbox" || /^(?:q|query|search|search_query|keyword|keywords)$/i.test(node.name || "") || !!node.closest?.("[role=search]");
        const lock = node.readOnly || node.getAttribute("aria-readonly") === "true";
        put("field", nameOf(node, kind), valueOf(node, kind), lock ? "pt" : "pft", (isSearch ? SEARCH : 0) | (type === "password" ? PASSWORD : 0) | (isOne ? ONE_LINE : 0));
      } else if (kind === "box") {
        const isList = tag === "SELECT";
        put("box", nameOf(node, kind), valueOf(node, kind), isList ? "ct" : node.isContentEditable || tag === "INPUT" ? "pft" : "pt", tag === "INPUT" ? ONE_LINE : 0);
        if (!isList) inside(node, {...next, isTold: true, isPressed: true});
      } else if (kind === "slider") {
        put("slider", nameOf(node, kind), valueOf(node, kind), tag === "INPUT" ? "ct" : "t");
      } else if (kind === "file") {
        const chosen = [...(element.files || [])].map((file) => file.name).join(", ");
        put("button", tidy(`${nameOf(element, "file") || textsOf(node) || "Choose a file"}${chosen ? `: ${chosen}` : ""}`), "", "a");
      } else if (kind === "picture") {
        const name = nameOf(node, kind);
        area = areaOf(node);
        if (!around.isTold && name) {
          if (Math.min(area[2] - area[0], area[3] - area[1]) >= SMALLEST_PICTURE) put("picture", name, "", "", 0, []);
          else say(` ${name} `, node, around, false);
        }
      } else if (PRESSABLE.has(kind)) {
        const name = element === node ? nameOf(node, kind) : tidy(node.innerText) || nameOf(element, kind);
        const hasMore = kind === "entry" && !!node.querySelector(INSIDE);
        if (isInline && !around.isTold && !around.isInRow && line) say(` ${name} `, node, around, false);
        put(kind, name, "", "p");
        if (hasMore) {
          const outer = line;
          line = null;
          inside(node, {...next, depth: around.depth + 1, isTold: true, isPressed: true});
          line = outer;
        }
      } else if (kind === "heading") {
        const only = node.querySelectorAll(INSIDE);
        const name = labelled(node) || textsOf(node);
        if (only.length === 1 && name && tidy(only[0].innerText) === name) {
          inside(node, next);
          around.heading.number = numberOf(only[0]);
        } else if (name) {
          put("heading", name, "", "", 0, []);
          around.heading.number = numberOf(node);
          if (only.length) inside(node, {...next, depth: around.depth + 1, isTold: true});
        }
      } else if (kind === "dialog") {
        const title = nameOf(node, kind) || tidy(node.querySelector("h1,h2,h3,[role=heading]")?.innerText);
        const number = put("dialog", title, "", "", 0, [])[0];
        flush();
        inside(node, {...next, depth: around.depth + 1, dialog: number, heading: {number: 0}, isTold: false, isPressed: false});
        flush();
      } else if (tag === "IFRAME" || tag === "FRAME") {
        area = areaOf(node);
        if (area[2] - area[0] >= SMALLEST_FRAME[0] && area[3] - area[1] >= SMALLEST_FRAME[1]) {
          put("part", tidy(node.title || node.name), "", "F", 0, []);
        }
      } else {
        const canScroll = scrolls(node, style);
        const name = kind === "list" ? nameOf(node, kind) : PARTS.has(role) ? labelled(node) : "";
        const isRowOfTable = (tag === "TR" || role === "row") && !around.isTold && node.textContent.length <= LONGEST_ROW;
        if ((name || canScroll) && !around.isTold) {
          put(kind === "list" ? "list" : "part", name, "", canScroll ? "s" : "", 0, []);
          next = {...next, depth: around.depth + 1};
        }
        inside(node, isRowOfTable ? {...next, isInRow: true} : next);
      }
      if (isBlock) flush();
    }

    const start = {depth: 0, dialog: 0, heading: {number: 0}, clip: whole, isTold: false, isPressed: false, isPointer: false, isInRow: false};
    const modal = openModal();
    if (modal) walk(modal, start);
    else if (document.body) inside(document.body, start);
    flush();
    return {
      document: id, title: document.title, address: location.href, controls: found, isCut: found.length > MOST_CONTROLS, ready: document.readyState,
      scroll: [Math.round(scrollY), Math.round(document.documentElement.scrollHeight), innerHeight],
    };
  }

  function openModal() {
    // While such a dialog is open, nothing behind it can be used.
    const dialogs = [...document.querySelectorAll('dialog[open],[aria-modal="true"]')].filter((one) => {
      if (!one.checkVisibility({visibilityProperty: true}) || one.closest('[aria-hidden="true"]')) return false;
      const area = meet(areaOf(one), [0, 0, innerWidth, innerHeight]);
      if (!hasRoom(area) || !one.querySelector(INSIDE)) return false;
      return lies(at((area[0] + area[2]) / 2, (area[1] + area[3]) / 2), one);
    });
    return dialogs.at(-1) || null;
  }

  // Using it

  function at(x, y) {
    let element = document.elementFromPoint(x, y);
    while (element?.shadowRoot) {
      const inner = element.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === element) break;
      element = inner;
    }
    return element;
  }

  function hits(x, y, element) {
    const there = at(x, y);
    if (!there) return false;
    if (lies(there, element)) return true;
    // A press on the label is a press on its box. A picture or a layer inside the same small thing counts too.
    const label = there.closest?.("label");
    return !!label && (label.control === element || label === element);
  }

  function pointOf(element) {
    const inView = (box) => box.right > 0 && box.bottom > 0 && box.left < innerWidth && box.top < innerHeight;
    const find = () => {
      for (const box of element.getClientRects()) {
        if (box.width < 1 || box.height < 1 || !inView(box)) continue;
        for (const [across, down] of [[0.5, 0.5], [0.25, 0.5], [0.75, 0.5], [0.5, 0.25], [0.5, 0.75], [0.1, 0.2], [0.9, 0.8]]) {
          const x = box.left + box.width * across, y = box.top + box.height * down;
          if (x >= 0 && y >= 0 && x < innerWidth && y < innerHeight && hits(x, y, element)) return [x, y];
        }
      }
      return null;
    };
    let found = find();
    if (!found) {
      element.scrollIntoView({block: "center", inline: "nearest", behavior: "instant"});
      found = find();
    }
    if (found) return {x: found[0], y: found[1], covered: ""};
    for (const child of element.children || []) {
      const inner = child.getClientRects().length ? pointOf(child) : null;
      if (inner && !inner.covered) return inner;
    }
    const box = element.getBoundingClientRect();
    const over = at(box.left + box.width / 2, box.top + box.height / 2);
    return {x: box.left + box.width / 2, y: box.top + box.height / 2, covered: over ? cut(nameOf(over, "") || over.tagName.toLowerCase(), 80) : "nothing there"};
  }

  function point(number) {
    const node = nodeOf(number);
    if (!node) return null;
    return pointOf(node.nodeType === Node.TEXT_NODE ? node.parentElement : node);
  }

  function boxOf(number) {
    const node = nodeOf(number);
    if (!node) return null;
    const box = node.getBoundingClientRect(), style = getComputedStyle(node);
    return [box.left + node.clientLeft + parseFloat(style.paddingLeft), box.top + node.clientTop + parseFloat(style.paddingTop)];
  }

  function fieldOf(number) {
    const node = nodeOf(number);
    return node && node.tagName === "LABEL" ? node.control : node;
  }

  function focus(number, everything) {
    const element = fieldOf(number);
    if (!element) return false;
    if (!lies(focused(), element)) element.focus({preventScroll: false});
    if (!lies(focused(), element)) return false;
    const range = document.createRange(), selection = getSelection();
    if (typeof element.select === "function") {
      const end = element.value.length;
      try {
        if (everything) element.select();
        else element.setSelectionRange(end, end);
      } catch { /* fields for numbers and dates have no cursor of their own */ }
    } else if (element.isContentEditable) {
      range.selectNodeContents(element);
      if (!everything) range.collapse(false);
      selection.removeAllRanges();
      selection.addRange(range);
    }
    return true;
  }

  function put(number, value) {
    // For dates, times, colours and sliders, which take no typing. The page hears of it as if the owner had done it.
    const element = fieldOf(number);
    if (!element) return false;
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(element), "value").set.call(element, value);
    for (const type of ["input", "change"]) element.dispatchEvent(new Event(type, {bubbles: true}));
    return element.value;
  }

  function choose(number, option) {
    const element = fieldOf(number), wanted = tidy(option).toLowerCase();
    if (!element) return null;
    const all = [...element.options].filter((one) => !one.disabled);
    const names = all.map((one) => tidy(one.text));
    const place = names.findIndex((name) => name === tidy(option));
    const found = all[place >= 0 ? place : names.findIndex((name) => name.toLowerCase() === wanted)];
    if (!found) return {options: names.slice(0, 200)};
    if (element.multiple) found.selected = !found.selected;
    else Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "selectedIndex").set.call(element, found.index);
    for (const type of ["input", "change"]) element.dispatchEvent(new Event(type, {bubbles: true}));
    return {chosen: tidy(found.text)};
  }

  function scroll(number, to) {
    let element = number ? nodeOf(number) : document.scrollingElement || document.documentElement;
    if (!element) return false;
    if (number && !(element.scrollHeight > element.clientHeight + 8 || element.scrollWidth > element.clientWidth + 8)) {
      element.scrollIntoView({block: "center", behavior: "instant"});
      return true;
    }
    if (!number && element.scrollHeight <= innerHeight + 8) element = mainScroller() || element;
    const down = (element === document.scrollingElement ? innerHeight : element.clientHeight) * 0.85;
    const aside = (element === document.scrollingElement ? innerWidth : element.clientWidth) * 0.85;
    const [left, top] = {up: [0, -down], down: [0, down], left: [-aside, 0], right: [aside, 0]}[to];
    element.scrollBy({left, top, behavior: "instant"});
    return true;
  }

  function mainScroller() {
    // Many pages that look like a program scroll a part of them and never themselves.
    let best = null, most = 0;
    for (const element of document.querySelectorAll("div,main,section,ul")) {
      if (element.clientHeight < innerHeight / 3 || element.scrollHeight <= element.clientHeight + 8) continue;
      if (!/auto|scroll|overlay/.test(getComputedStyle(element).overflowY)) continue;
      const size = element.clientWidth * element.clientHeight;
      if (size > most) [best, most] = [element, size];
    }
    return best;
  }

  function addressOf(number) {
    // What a link leads to, or what a picture or a video shows.
    const node = nodeOf(number);
    if (!node) return null;
    const shows = (one) => one.currentSrc || one.src || one.querySelector?.("source[src]")?.src || "";
    if (node.tagName === "A") return node.href;
    if (/^(?:IMG|VIDEO|AUDIO)$/.test(node.tagName)) return shows(node);
    const inner = node.querySelector?.("video,audio,img") || node.closest?.("a[href]") || node.querySelector?.("a[href]");
    return inner ? (inner.tagName === "A" ? inner.href : shows(inner)) : "";
  }

  async function giveFile(address, name) {
    // Only for what the page itself holds, or its own site. The browser takes it as a download.
    const answer = await fetch(address);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await answer.blob());
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return true;
  }

  function hasLink(address) {
    return [...document.links].some((link) => link.href === address);
  }

  function text() {
    const inner = openModal() || document.querySelector("article,main,[role=main]");
    const whole = document.body?.innerText || "";
    const part = inner?.innerText || "";
    return cut((part.length > whole.length / 4 ? part : whole).replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n\n").trim(), 200000);
  }

  new MutationObserver(() => { changed = performance.now(); }).observe(document, {subtree: true, childList: true, characterData: true});

  globalThis.jarvis = {
    read, point, pointOf, boxOf, focus, put, choose, scroll, text, numberOf, nodeOf, fieldOf, nameOf, tidy, at, lies, areaOf, hasRoom,
    addressOf, giveFile, hasLink, document: id,
    quiet: () => ({ready: document.readyState, still: performance.now() - changed, address: location.href, title: document.title, hasBody: !!document.body}),
    press: (number) => { const node = nodeOf(number); node?.click?.(); return !!node; },
    type: (number) => { const element = fieldOf(number); return element ? (element.type || (element.isContentEditable ? "editor" : "")).toLowerCase() : null; },
  };
})();
