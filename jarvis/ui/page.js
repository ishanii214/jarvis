// The page of the window. Python sends lists of events to jarvis.receive(), and the page calls Python through ask().
// What Claude or a web page has written only ever becomes text: nothing here builds HTML from a string.

(() => {
  "use strict";

  const MOST_TURNS = 200;
  const MOST_STEPS = 50;
  const MANY_NOTICES = 3;
  const DRAW_EVERY = 100;
  const IDLE_AFTER = 400;
  const ABOVE_LATEST = 36;
  const LINE_SHOWN = 5000;
  const TOO_SOON = 700;
  const JUST_IN_FRONT = 400;
  const CALM_LEVEL_EVERY = 250;
  const LONGEST_START = 60000;
  const SLOW_START = "Jarvis is taking much longer than usual to get ready. If it isn't ready in another minute, " +
    "close it and start it again.";

  const get = id => document.getElementById(id);
  const body = document.body;
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  function make(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  }

  function makeButton(className, text, action) {
    const button = make("button", className, text);
    button.type = "button";
    button.addEventListener("click", action);
    return button;
  }

  function ask(name, ...given) {
    window.pywebview?.api?.[name]?.(...given).catch(() => {});
  }

  // Boxes that scroll along with what is added, unless the owner has scrolled up to read

  class Follower {
    constructor(box, lowest = () => Infinity) {
      this.box = box;
      this.lowest = lowest;
      this.ownPlace = 0;
      this.follows = true;
      box.addEventListener("scroll", () => {
        if (box.scrollTop !== this.ownPlace) this.follows = box.scrollHeight - box.clientHeight - box.scrollTop < 4;
        showMoreBelow();
      });
    }

    get follows() {
      return this.box.classList.contains("follows");
    }

    set follows(on) {
      this.box.classList.toggle("follows", on);
    }

    goOn() {
      const {box} = this;
      const place = Math.min(box.scrollHeight - box.clientHeight, this.lowest());
      // It never goes back from where the owner has scrolled to.
      if (!this.follows || (place < box.scrollTop && box.scrollTop !== this.ownPlace)) return;
      box.scrollTop = place;
      this.ownPlace = box.scrollTop;
    }
  }

  const log = get("log");
  const talk = new Follower(log, startOfLatest);
  const activity = new Follower(get("steps"));
  let latest = null;

  function startOfLatest() {
    // What is being read aloud stays in sight from its beginning, with its label above it.
    if (!latest?.isConnected) return Infinity;
    return log.scrollTop + latest.getBoundingClientRect().top - log.getBoundingClientRect().top - ABOVE_LATEST;
  }

  function follow() {
    talk.goOn();
    activity.goOn();
    showMoreBelow();
  }

  function showEnd() {
    latest = null;
    talk.follows = true;
  }

  function showMoreBelow() {
    get("more").hidden = !hasMoreBelow(log);
    get("card-more").hidden = !hasMoreBelow(get("card-body"));
  }

  function hasMoreBelow(box) {
    // The empty space at the end is nothing to scroll down for.
    const texts = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    let last = texts.lastChild();
    while (last && !last.data.trim()) last = texts.previousNode();
    if (!last) return false;
    const range = document.createRange();
    range.selectNodeContents(last);
    return range.getBoundingClientRect().bottom > box.getBoundingClientRect().bottom + 1;
  }

  // The reactor. Angles are in degrees from the top, clockwise.

  const SVG = "http://www.w3.org/2000/svg";
  const SPEEDS = {starting: 1, idle: 1, listening: 2, speaking: 2, thinking: 8};
  const turning = ["outer", "sweep", "inner"].map(name => document.querySelector(`.${name}`));
  const disc = document.querySelector(".disc");
  const segments = [];
  let isOnBattery = false;
  let level = 0;
  let levelDrawn = 0;
  let levelTimer = 0;
  let idle = null;
  let idleTimer = 0;

  function draw(group, tag, attributes, className) {
    const shape = document.createElementNS(SVG, tag);
    for (const name in attributes) shape.setAttribute(name, attributes[name]);
    if (className) shape.setAttribute("class", className);
    document.querySelector(`.${group}`).append(shape);
    return shape;
  }

  function point(radius, angle) {
    const turn = (angle - 90) * Math.PI / 180;
    return `${(radius * Math.cos(turn)).toFixed(3)} ${(radius * Math.sin(turn)).toFixed(3)}`;
  }

  function arc(radius, from, to) {
    return `M${point(radius, from)}A${radius} ${radius} 0 0 1 ${point(radius, to)}`;
  }

  // A click on the ring, or its key: the owner wants to say something now.
  let inFrontSince = 0;
  let hasSpokenUpAt = -TOO_SOON;

  function speakUp(event) {
    // When it was pressed. On a busy PC the page hears of it later, and of two clicks at different times.
    const now = event.timeStamp;
    // One click can do two things: bring the window to the front, and hit the ring by chance. That mustn't end a job.
    const isByChance = body.dataset.state === "thinking" && now - inFrontSince < JUST_IN_FRONT;
    // The next click ends the sentence, so whoever double-clicks would send half of one.
    const isSecond = now - hasSpokenUpAt < TOO_SOON;
    if (event.repeat || isByChance || isSecond) return;
    hasSpokenUpAt = now;
    ask("talk");
  }

  function drawReactor() {
    for (let n = 0; n < 60; n++) {
      const isFifth = n % 5 === 0;
      const [x1, y1] = point(isFifth ? 110 : 113, n * 6).split(" ");
      const [x2, y2] = point(117, n * 6).split(" ");
      draw("ticks", "line", {x1, y1, x2, y2}, isFifth ? "fifth" : "");
    }
    for (let n = 0; n < 24; n++) {
      draw("outer", "path", {d: arc(102, n * 15 + 2, n * 15 + 13)}, n % 8 === 0 ? "bright" : "");
    }
    for (const [from, to] of [[0, 80], [110, 150], [200, 215]]) {
      const length = to - from;
      draw("sweep", "circle", {
        r: 92, pathLength: 360, "stroke-dasharray": `${length} ${360 - length}`, transform: `rotate(${from - 90})`,
      });
    }
    for (let n = 0; n < 40; n++) {
      segments.push(draw("level", "path", {d: arc(77, 181.5 + n * 9, 187.5 + n * 9)}));
    }
    for (let n = 0; n < 5; n++) draw("chase", "path", {d: arc(77, n * 9 + 1.5, n * 9 + 7.5)});
    for (let n = 0; n < 6; n++) draw("inner", "path", {d: arc(59, n * 60 + 6, n * 60 + 54)});
  }

  function takeState(event) {
    // Between two other states Jarvis is often idle for a moment, which would only flicker.
    if (event.state !== "idle" || body.dataset.state === "idle") {
      stopWaitingForIdle();
      showState(event);
      return;
    }
    idle = event;
    idleTimer ||= setTimeout(() => {
      stopWaitingForIdle();
      showState(idle);
    }, IDLE_AFTER);
    level = 0;
    drawLevel();
  }

  function stopWaitingForIdle() {
    clearTimeout(idleTimer);
    idleTimer = 0;
  }

  function showState({state, word, hint}) {
    body.dataset.state = state;
    watchStart();
    get("word").textContent = word;
    get("hint").textContent = hint;
    turnRings();
    if (state !== "listening" && state !== "speaking") level = 0;
    drawLevel();
  }

  function turnRings() {
    const {state} = body.dataset;
    // Turning costs a sixth of a processor core all the time, which a battery shouldn't pay for while nothing happens.
    const speed = state === "idle" && isOnBattery ? 0 : SPEEDS[state] ?? 0;
    for (const animation of turning.flatMap(group => group.getAnimations())) {
      if (speed) {
        animation.playbackRate = speed;
        animation.play();
      } else {
        animation.pause();
      }
    }
  }

  function showBattery(text) {
    // "82%" runs on it. "82%, charging" doesn't, and neither does "none".
    const wasOnBattery = isOnBattery;
    isOnBattery = text.endsWith("%");
    if (isOnBattery !== wasOnBattery) turnRings();
  }

  function showLevel({value}) {
    if (document.hidden || idleTimer || !["listening", "speaking"].includes(body.dataset.state)) return;
    level = value;
    const wait = calm.matches ? levelDrawn + CALM_LEVEL_EVERY - performance.now() : 0;
    if (wait <= 0) drawLevel();
    else levelTimer ||= setTimeout(drawLevel, wait);
  }

  function drawLevel() {
    clearTimeout(levelTimer);
    levelTimer = 0;
    levelDrawn = performance.now();
    const lit = body.dataset.state === "approval" ? 20 : level;
    // The segments go round from the bottom, and light up on both sides alike.
    segments.forEach((segment, n) => segment.classList.toggle("lit", Math.min(n, 39 - n) < lit));
    disc.style.transform = `scale(${0.92 + 0.008 * level})`;
  }

  // Markdown: text is split into blocks, and each block knows how to draw itself.

  const FENCE = /^ {0,3}(`{3,}|~{3,})/;
  const HEADING = /^ {0,3}#{1,6} +/;
  const QUOTE = /^ {0,3}> ?/;
  const ITEM = /^( *)([-*+]|(\d{1,9})[.)])( +|$)/;
  const DEEPEST = 3;
  const MOST_OPEN_MARKS = 8;

  function blocksOf(text, depth = 0) {
    const lines = text.split("\n");
    const blocks = [];
    for (let at = 0; at < lines.length;) {
      if (!lines[at].trim()) {
        at++;
        continue;
      }
      const read = readerFor(lines, at, depth);
      const [end, draw] = read(lines, at, depth);
      blocks.push({source: lines.slice(at, end).join("\n"), draw});
      at = end;
    }
    return blocks;
  }

  function readerFor(lines, at, depth) {
    const line = lines[at];
    if (FENCE.test(line)) return readCode;
    if (HEADING.test(line)) return readHeading;
    if (depth < DEEPEST && QUOTE.test(line)) return readQuote;
    if (depth < DEEPEST && ITEM.test(line)) return readList;
    if (isTable(lines, at)) return readTable;
    return readParagraph;
  }

  function addBlocks(parent, text, depth) {
    for (const block of blocksOf(text, depth)) parent.append(block.draw());
    return parent;
  }

  function readCode(lines, at) {
    const mark = FENCE.exec(lines[at])[1];
    const isEnd = line => line.trim().startsWith(mark) && !line.trim().replaceAll(mark[0], "");
    let end = at + 1;
    while (end < lines.length && !isEnd(lines[end])) end++;
    const code = lines.slice(at + 1, end).join("\n");
    return [end + 1, () => {
      const box = make("pre");
      box.append(make("code", "", code));
      return box;
    }];
  }

  function readHeading(lines, at) {
    // It may end with more of the same marks, which don't belong to it. In "About C#" the mark does.
    const text = lines[at].replace(HEADING, "").trimEnd();
    let end = text.length;
    while (text[end - 1] === "#") end--;
    const isMark = !end || text[end - 1] === " ";
    return [at + 1, () => addInline(make("h3"), isMark ? text.slice(0, end).trimEnd() : text)];
  }

  function readQuote(lines, at, depth) {
    let end = at;
    while (end < lines.length && QUOTE.test(lines[end])) end++;
    const inside = lines.slice(at, end).map(line => line.replace(QUOTE, "")).join("\n");
    return [end, () => addBlocks(make("blockquote"), inside, depth + 1)];
  }

  function readList(lines, at, depth) {
    const [, margin, , number] = ITEM.exec(lines[at]);
    const items = [];
    let end = at;
    while (end < lines.length) {
      const found = ITEM.exec(lines[end]);
      if (!found || found[1].length > margin.length + 1 || !found[3] !== !number) break;
      const next = endOfItem(lines, end, found[1].length);
      const width = found[0].length;
      const inside = lines.slice(end + 1, next).map(line => line.replace(new RegExp(`^ {0,${width}}`), ""));
      items.push([lines[end].slice(width), ...inside].join("\n"));
      end = next;
    }
    return [end, () => {
      const list = make(number ? "ol" : "ul");
      if (number) list.start = Number(number);
      list.append(...items.map(item => addBlocks(make("li"), item, depth + 1)));
      return list;
    }];
  }

  function endOfItem(lines, at, margin) {
    // To an item belongs what is indented more than its own mark, also after empty lines.
    let end = at + 1;
    for (let next = end; next < lines.length; next++) {
      if (!lines[next].trim()) continue;
      if (lines[next].search(/\S/) <= margin + 1) {
        const goesOn = ITEM.test(lines[next]);
        return goesOn ? next : end;
      }
      end = next + 1;
    }
    return end;
  }

  function cellsOf(line) {
    return line.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map(cell => cell.trim());
  }

  function isTable(lines, at) {
    if (!lines[at].includes("|") || !lines[at + 1]?.includes("-")) return false;
    const rule = cellsOf(lines[at + 1]);
    return rule.length === cellsOf(lines[at]).length && rule.every(cell => /^:?-+:?$/.test(cell));
  }

  function readTable(lines, at) {
    let end = at + 2;
    while (end < lines.length && lines[end].includes("|")) end++;
    return [end, () => {
      const box = make("div", "table");
      const table = make("table");
      for (const [n, line] of [lines[at], ...lines.slice(at + 2, end)].entries()) {
        const row = make("tr");
        for (const cell of cellsOf(line)) row.append(addInline(make(n ? "td" : "th"), cell));
        table.append(row);
      }
      box.append(table);
      return box;
    }];
  }

  function readParagraph(lines, at, depth) {
    let end = at + 1;
    while (end < lines.length && lines[end].trim() && readerFor(lines, end, depth) === readParagraph) end++;
    const text = lines.slice(at, end).map(line => line.trim()).join("\n");
    return [end, () => addInline(make("p"), text)];
  }

  // Markdown inside a line

  const LINK = /\[([^\[\]]+)\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)/y;

  function addInline(parent, text, canLink = true) {
    // The first is a Windows path, in which backslashes and underscores are nothing but themselves.
    const marks = /\b[a-z]:\\[^\s<>"`|*]*|\\[\\*_`[\]#|]|`+|\*+|_+|\[|https?:\/\/[^\s<>"`|*]+|\n/gi;
    const pieces = [];
    const open = [];
    const codeEnds = endsOfCode(text);
    let from = 0;
    for (let found; (found = marks.exec(text));) {
      const [mark] = found;
      const at = found.index;
      let end = at + mark.length;
      if (at > from) pieces.push(text.slice(from, at));
      if (mark === "\n") {
        pieces.push(make("br"));
      } else if (mark[0] === "\\") {
        pieces.push(mark[1]);
      } else if (mark[0] === "`") {
        const close = codeEnds.get(at);
        pieces.push(close ? make("code", "", withoutPadding(text.slice(end, close))) : mark);
        if (close) end = close + mark.length;
      } else if (mark === "[") {
        LINK.lastIndex = at;
        const link = canLink && LINK.exec(text);
        const address = link && webAddress(link[2]);
        pieces.push(address ? linkButton(addInline(make("span"), link[1], false).childNodes, address) : mark);
        if (address) end = at + link[0].length;
      } else if (mark[0] === "*" || mark[0] === "_") {
        takeEmphasis(pieces, open, text, at, mark);
      } else {
        const plain = withoutEnding(mark);
        const address = canLink && webAddress(plain);
        pieces.push(address ? linkButton([plain], address) : plain);
        end = at + plain.length;
      }
      from = marks.lastIndex = end;
    }
    pieces.push(text.slice(from));
    for (const piece of pieces) parent.append(piece.text ?? piece);
    parent.normalize();
    return parent;
  }

  function endsOfCode(text) {
    // For every run of backticks, where the next run of the same length is
    const ends = new Map();
    const next = new Map();
    for (const run of [...text.matchAll(/`+/g)].reverse()) {
      ends.set(run.index, next.get(run[0].length));
      next.set(run[0].length, run.index);
    }
    return ends;
  }

  function withoutPadding(code) {
    const isPadded = code.startsWith(" ") && code.endsWith(" ") && code.trim();
    return isPadded ? code.slice(1, -1) : code;
  }

  function takeEmphasis(pieces, open, text, at, mark) {
    const isWord = letter => /[\p{L}\p{N}]/u.test(letter ?? "");
    const isSpace = letter => !letter?.trim();
    const [before, after] = [text[at - 1], text[at + mark.length]];
    // An underscore inside a word belongs to the word, as in a file name.
    const canClose = !isSpace(before) && !(mark[0] === "_" && isWord(after));
    const canOpen = !isSpace(after) && !(mark[0] === "_" && isWord(before)) && !(isWord(before) && !isWord(after));
    let left = mark.length;
    while (canClose && left && open.some(start => start.text[0] === mark[0])) {
      while (open.at(-1).text[0] !== mark[0]) open.pop();
      const start = open.at(-1);
      const size = Math.min(2, left, start.text.length);
      const inside = pieces.splice(start.at + 1);
      const element = make(size === 2 ? "strong" : "em");
      for (const piece of inside) element.append(piece.text ?? piece);
      pieces.push(element);
      start.text = start.text.slice(size);
      if (!start.text) open.pop();
      left -= size;
    }
    if (!left) return;
    const rest = {text: mark.slice(0, left), at: pieces.length};
    pieces.push(rest);
    if (canOpen) open.push(rest);
    if (open.length > MOST_OPEN_MARKS) open.shift();
  }

  function withoutEnding(address) {
    // A full stop or a bracket behind an address isn't part of it, unless the bracket was opened inside.
    let unopened = address.split(")").length - address.split("(").length;
    let end = address.length;
    while (/[.,;:!?'\])}]/.test(address[end - 1])) {
      if (address[end - 1] === ")" && unopened-- <= 0) break;
      end--;
    }
    return address.slice(0, end);
  }

  function webAddress(text) {
    let address;
    try {
      address = new URL(text);
    } catch {
      return null;
    }
    const isPlain = /^https?:\/\//i.test(text) && !address.username && !address.password;
    return isPlain ? address : null;
  }

  function linkButton(label, address) {
    const button = makeButton("link", "", () => ask("open_link", address.href));
    button.title = address.href;
    button.append(apart(...label));
    // An address that is there in full needn't repeat its host. "a.com" doesn't show that a link leads to "a.co".
    const start = `${address.protocol}//${address.host}`;
    const text = button.textContent.toLowerCase();
    const showsHost = text.startsWith(start) && ["/", "?", "#", undefined].includes(text[start.length]);
    if (!showsHost) button.append(" ", make("span", "", `(${address.host})`));
    return button;
  }

  function apart(...parts) {
    // Strangers write these. In a <bdi>, a mark for writing backwards can't turn round what comes after it.
    const name = make("bdi");
    name.append(...parts);
    return name;
  }

  // The conversation

  let reply = null;

  class Stretch {
    // A part of a reply that is spoken or read in one go. While it grows, only its last blocks are drawn again.
    constructor(turn) {
      this.box = make("div", "stretch");
      this.text = "";
      this.drawn = [];
      this.timer = 0;
      turn.append(this.box);
      latest = this.box;
    }

    add(text) {
      this.text += text;
      this.timer ||= setTimeout(() => this.draw(), this.drawn.length ? DRAW_EVERY : 0);
    }

    draw() {
      clearTimeout(this.timer);
      this.timer = 0;
      const blocks = blocksOf(this.text);
      let same = 0;
      while (same < blocks.length && blocks[same].source === this.drawn[same]) same++;
      while (this.box.children.length > same) this.box.lastChild.remove();
      for (const block of blocks.slice(same)) this.box.append(block.draw());
      this.drawn = blocks.map(block => block.source);
      follow();
    }
  }

  function addTurn(kind, who, time) {
    const turn = make("div", `turn ${kind}`);
    const label = make("p", "label", who);
    if (time) label.append(" ", make("time", "", time));
    turn.append(label);
    log.append(turn);
    while (log.children.length > MOST_TURNS) log.firstElementChild.remove();
    return turn;
  }

  function endStretch() {
    reply?.stretch?.draw();
    if (reply) reply.stretch = null;
  }

  function closeReply({note}) {
    if (!reply) return;
    endStretch();
    reply.turn.classList.remove("open");
    if (note) reply.turn.append(make("p", "stopped", note));
    reply = null;
  }

  function addSources({items}) {
    const turn = reply?.turn ?? [...log.querySelectorAll(".jarvis")].at(-1);
    if (!turn) return;
    endStretch();
    const box = make("div", "sources");
    const list = make("ul");
    for (const {title, url, host} of items) {
      const button = makeButton("quiet", "", () => ask("open_link", url));
      button.title = url;
      button.append(apart(title), " ", make("span", "", host));
      const item = make("li");
      item.append(button);
      list.append(item);
    }
    box.append(make("p", "label", "Sources"), list);
    turn.append(box);
  }

  function addProblem({text, link_label, link}) {
    const turn = addTurn("problem", "Problem");
    turn.append(make("p", "said", text));
    if (link) turn.append(makeButton("", link_label, () => ask("open_link", link)));
  }

  // Notices

  const notices = new Map();
  const dismissAll = makeButton("quiet", "Dismiss all", () => {
    for (const id of notices.keys()) removeNotice(id);
    get("input").focus();
  });

  function addNotice(id, className, text, action) {
    const row = make("div", `notice ${className}`);
    row.setAttribute("role", "alert");
    const buttons = make("div");
    if (action) buttons.append(action);
    buttons.append(makeButton("quiet", "Dismiss", () => {
      removeNotice(id);
      get("input").focus();
    }));
    row.append(make("p", "", text), buttons);
    if (notices.has(id)) notices.get(id).replaceWith(row);
    else get("notices").append(row);
    notices.set(id, row);
    placeDismissAll();
  }

  function removeNotice(id) {
    notices.get(id)?.remove();
    notices.delete(id);
    placeDismissAll();
  }

  function placeDismissAll() {
    const buttons = get("notices").querySelector(".notice div");
    if (notices.size < MANY_NOTICES) dismissAll.remove();
    else if (dismissAll.parentElement !== buttons) buttons.append(dismissAll);
  }

  function removeReminders() {
    for (const id of notices.keys()) if (id.startsWith("reminder-")) removeNotice(id);
  }

  // When a start stands still, nothing may come from Python any more. So the page has to notice by itself.
  let startTimer = 0;

  function watchStart() {
    clearTimeout(startTimer);
    removeNotice("slow-start");
    if (body.dataset.state === "starting") {
      startTimer = setTimeout(addNotice, LONGEST_START, "slow-start", "", SLOW_START);
    }
  }

  function showNotice({id, text, action, action_label, link}) {
    const actions = {
      mic: () => ask("set_mic", true),
      link: () => ask("open_link", link),
      voice_panel: () => ask("open_voice_panel"),
    };
    const known = Object.hasOwn(actions, action);
    addNotice(`notice-${id}`, "", text, known && makeButton("quiet", action_label, actions[action]));
  }

  // Activity

  const HOW = {
    running: "Running", waiting: "Needs OK", failed: "Failed", declined: "Declined", stopped: "Stopped",
    not_run: "Not run",
  };
  const steps = new Map();

  function lasted(seconds) {
    if (seconds >= 60) return `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s`;
    return seconds >= 10 ? `${Math.floor(seconds)} s` : `${Math.max(seconds, 0.1).toFixed(1)} s`;
  }

  function showStep({id, label, detail, status, seconds}) {
    let step = steps.get(id);
    if (!step) {
      const row = make("li", "step");
      row.append(make("span", "mark"), make("span", "name"), make("span", "how"));
      get("steps").append(row);
      step = {row, began: performance.now()};
      steps.set(id, step);
      if (steps.size > MOST_STEPS) {
        const [oldest] = steps.keys();
        steps.get(oldest).row.remove();
        steps.delete(oldest);
      }
    }
    const {row} = step;
    row.dataset.status = Object.hasOwn(HOW, status) ? status : "done";
    row.querySelector(".name").textContent = label;
    row.querySelector(".how").textContent = HOW[status] ?? lasted(seconds);
    row.querySelector("small")?.remove();
    if (detail) row.append(make("small", "", detail));
  }

  function showRunningTimes() {
    for (const {row, began} of steps.values()) {
      const seconds = (performance.now() - began) / 1000;
      if (row.dataset.status === "running" && seconds >= 2) {
        row.querySelector(".how").textContent = lasted(Math.floor(seconds));
      }
    }
  }

  function showAgents({skill, round, agents}) {
    const isResting = agents.every(agent => agent.state === "idle");
    get("agents").classList.toggle("resting", isResting);
    const build = document.querySelector(".build");
    build.hidden = isResting;
    build.querySelector(".skill").textContent = skill;
    build.querySelector(".round").textContent = /^\d/.test(round) ? `Round ${round}` : round;
    document.querySelectorAll(".agent").forEach((row, n) => {
      const {name, state, note} = agents[n];
      row.dataset.doing = state;
      row.querySelector("b").textContent = name;
      row.querySelector(".doing").textContent = note;
    });
  }

  // The card

  // What the second button stands for. Python only accepts the choice that the card really offers.
  const REMEMBER = {"Yes, until Jarvis closes": "session", "Always allow this skill": "always"};
  let card = null;

  function openCard(event) {
    const now = performance.now();
    card = {id: event.id, opened: now, ends: now + event.seconds * 1000, remember: REMEMBER[event.remember_label]};
    const shown = card;
    // The owner sees it from the next frame on. On a busy PC, or if the window was minimised, that is later.
    requestAnimationFrame(() => requestAnimationFrame(() => { shown.opened = performance.now(); }));
    get("card-title").textContent = event.title;
    get("card-yes").textContent = event.yes;
    get("card-remember").textContent = event.remember_label;
    get("card-remember").hidden = !event.remember_label;
    const rows = make("dl");
    for (const [label, text] of event.rows) {
      const row = make("div", "row");
      row.append(make("dt", "", label), make("dd", "", text));
      rows.append(row);
    }
    get("card-body").replaceChildren(rows, ...event.blocks.map(makeBlock));
    get("card").hidden = false;
    get("card-body").scrollTop = 0;
    setCovered(true);
    get("ring").disabled = event.click_only;
    showCardTime();
    allowVoicePanel();
    if (!get("input").value) get("card-title").focus();
  }

  function makeBlock({label, kind, text}) {
    const block = make("div", "block");
    const box = make("pre", kind === "text" ? "words" : "");
    if (kind === "text") box.textContent = text;
    else box.append(...codeLines(text, kind === "diff"));
    block.append(make("p", "label", label), box);
    return block;
  }

  function codeLines(text, isDiff) {
    return text.split("\n").map(line => {
      // Every line of a file has a sign or a space in front. The others say where in which file it is.
      const kind = isDiff ? {"+": "added", "-": "removed", " ": ""}[line[0]] ?? "place" : "";
      return make("code", `code-line ${kind}`, line);
    });
  }

  function closeCard({id}) {
    if (id !== card?.id) return;
    card = null;
    get("card").hidden = true;
    setCovered(false);
    get("ring").disabled = false;
    allowVoicePanel();
    get("input").focus();
  }

  function setCovered(isCovered) {
    // The card lies over these, so the keyboard mustn't get lost in them.
    log.inert = get("notices").inert = isCovered;
  }

  function answer(choice, event) {
    // A click or a key that was meant for something else mustn't agree to a card that has just come up. What counts is
    // when it was pressed: on a busy PC the page may hear of it a second later.
    if (!card || (choice !== "no" && event.timeStamp - card.opened < TOO_SOON)) return;
    ask("answer_card", card.id, choice);
  }

  function showCardTime() {
    if (!card) return;
    const seconds = Math.max(0, Math.ceil((card.ends - performance.now()) / 1000));
    const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    get("card-time").textContent = `No answer in ${time} counts as no`;
  }

  // What stands below the columns

  const MIC = {loading: "Mic loading", on: "Mic on", off: "Mic off", unavailable: "Mic unavailable"};
  let countdown = null;
  let lineTimer = 0;
  let sent = "";
  let sentAt = 0;

  function showSwitch(id, state, text) {
    get(id).dataset.is = state;
    get(id).textContent = text;
    get(id).disabled = state === "loading";
  }

  function showCountdown() {
    if (!countdown) return;
    const seconds = Math.max(0, Math.ceil((countdown.ends - performance.now()) / 1000));
    const when = countdown.at ? `at ${countdown.at}` : `in ${seconds} ${seconds === 1 ? "second" : "seconds"}`;
    const line = get("countdown").querySelector("p");
    const text = `${countdown.text} ${when}`;
    // A screen reader reads out every change, also one to the same words.
    if (line.textContent !== text) line.textContent = text;
  }

  function showLine(text) {
    clearTimeout(lineTimer);
    get("line").textContent = text;
    get("line").hidden = !text;
    if (text) lineTimer = setTimeout(showLine, LINE_SHOWN, "");
  }

  function send() {
    const {value} = get("input");
    if (!value.trim()) return;
    sent = value;
    sentAt = 0;
    ask("send_text", sent);
  }

  function emptyInput() {
    // Whatever was typed after what was sent stays, and so does what has come back in front of it since.
    const {value} = get("input");
    const isThere = sent && value.startsWith(sent, sentAt);
    get("input").value = value.slice(0, sentAt) + (isThere ? value.slice(sentAt + sent.length) : "");
    sent = "";
    sentAt = 0;
    showEnd();
  }

  function giveBack({text}) {
    const input = get("input");
    const {value, selectionStart, selectionEnd} = input;
    const front = value ? `${text}\n` : text;
    input.value = front + value;
    input.setSelectionRange(selectionStart + front.length, selectionEnd + front.length);
    if (sent) sentAt += front.length;
  }

  function showNext({text}) {
    get("next").querySelector("span").textContent = text;
    get("next").hidden = !text;
  }

  // What covers the window: the panel of the first run, and the one for the voice

  function coverWith(panel, open, first) {
    const wasOpen = !panel.hidden;
    panel.hidden = !open;
    const isCovered = [...document.querySelectorAll(".panel")].some(other => !other.hidden);
    for (const part of document.querySelectorAll("main, #countdown, #bar, footer")) part.inert = isCovered;
    if (open && !wasOpen) first.focus();
    if (isCovered || !wasOpen) return;
    if (card && !get("input").value) get("card-title").focus();
    else get("input").focus();
  }

  function showKeyState(what, {open, message, kind}) {
    get(`${what}-status`).textContent = message;
    get(`${what}-status`).dataset.kind = kind;
    get(`${what}-save`).disabled = kind === "busy";
    const input = get(what === "key" ? "key-input" : "voice-key");
    if (kind === "busy" || !open) input.value = "";
  }

  function showKeyPanel(event) {
    showKeyState("key", event);
    coverWith(get("key-panel"), event.open, get("key-input"));
  }

  function saveKey() {
    if (!get("key-save").disabled) ask("save_key", get("key-input").value);
  }

  let voiceShown = {};
  let rowsShown = "";
  let wantsOtherKey = false;
  let hasVoicePanel = false;

  function showVoicePanel(event) {
    voiceShown = event;
    if (!event.open || event.kind === "ok") wantsOtherKey = false;
    const needsKey = !event.has_key || wantsOtherKey;
    get("voice-form").hidden = !needsKey;
    get("voice-choice").hidden = needsKey;
    get("voice-hindi").hidden = !event.hindi;
    get("voice-built-in").hidden = !event.has_key;
    get("voice-done").textContent = event.has_key ? "Done" : "Skip for now";
    get("voice-later").hidden = event.has_key;
    showVoices(event);
    showKeyState("voice", event);
    coverWith(get("voice-panel"), event.open, get(needsKey ? "voice-key" : "voice-title"));
  }

  function showVoices({voices, chosen, kind}) {
    // Rows that are still right stay as they are, and keep the focus.
    const rows = JSON.stringify(voices);
    if (rows !== rowsShown) get("voice-list").replaceChildren(...voices.map(makeVoiceRow));
    rowsShown = rows;
    for (const row of get("voice-list").children) {
      const choice = row.querySelector("input");
      choice.checked = choice.value === chosen;
      row.querySelector("button").disabled = kind === "busy";
    }
  }

  function makeVoiceRow({id, name, about}) {
    const choice = make("input");
    choice.type = "radio";
    choice.name = "voice";
    choice.value = id;
    choice.addEventListener("change", () => ask("choose_voice", id));
    const text = make("span");
    text.append(apart(name), " ", make("span", "about", about));
    const label = make("label");
    label.append(choice, text);
    const listen = makeButton("quiet", "Listen", () => ask("hear_voice", id));
    listen.setAttribute("aria-label", `Listen to ${name}`);
    const row = make("div", "voice-row");
    row.append(label, listen);
    return row;
  }

  function askForOtherKey() {
    wantsOtherKey = true;
    showVoicePanel({...voiceShown, message: "", kind: "info"});
    get("voice-key").focus();
  }

  function saveVoiceKey() {
    if (!get("voice-save").disabled) ask("save_voice_key", get("voice-key").value);
  }

  function showVoiceName({text, can_open}) {
    get("voice-name").textContent = text;
    hasVoicePanel = can_open;
    allowVoicePanel();
  }

  function allowVoicePanel() {
    // It would cover a card, or the last seconds before the PC shuts down.
    get("voice-name").disabled = !hasVoicePanel || Boolean(card) || Boolean(countdown && !countdown.at);
  }

  // Events from Python

  const actions = {
    state: takeState,
    level: showLevel,
    user: ({text, spoken, time}) => {
      addTurn("you", spoken ? "You, by voice" : "You", time).append(make("p", "said", text));
      // For what was typed, that was done when it was sent. It may have waited since.
      if (spoken) showEnd();
    },
    reply_open: ({time}) => {
      reply = {turn: addTurn("jarvis open", "Jarvis", time), stretch: null};
    },
    reply_text: ({text}) => {
      if (reply) (reply.stretch ??= new Stretch(reply.turn)).add(text);
    },
    reply_note: ({text}) => {
      endStretch();
      reply?.turn.append(make("p", "note", text));
    },
    reply_break: endStretch,
    reply_close: closeReply,
    reply_drop: () => {
      endStretch();
      reply?.turn.remove();
      reply = null;
    },
    sources: addSources,
    problem: addProblem,
    cleared: () => {
      endStretch();
      reply = null;
      log.replaceChildren();
      showEnd();
      removeReminders();
    },
    notice: showNotice,
    notice_clear: ({id}) => removeNotice(`notice-${id}`),
    reminder: ({id, text}) => addNotice(`reminder-${id}`, "reminder", text),
    step: showStep,
    agents: showAgents,
    card: openCard,
    card_close: closeCard,
    mic: ({state}) => showSwitch("mic", state, MIC[state]),
    voice: ({on}) => showSwitch("voice", on ? "on" : "off", on ? "Voice on" : "Voice off"),
    can_stop: ({on}) => {
      get("stop").disabled = !on;
    },
    status: event => {
      for (const place of document.querySelectorAll("[data-value]")) place.textContent = event[place.dataset.value];
      showBattery(event.battery);
    },
    countdown: ({text, seconds, at}) => {
      countdown = {text, at, ends: performance.now() + seconds * 1000};
      get("countdown").classList.toggle("last", !at);
      get("countdown").hidden = false;
      showCountdown();
      allowVoicePanel();
    },
    countdown_close: () => {
      countdown = null;
      get("countdown").hidden = true;
      allowVoicePanel();
    },
    hint: ({text}) => showLine(text),
    accepted: emptyInput,
    next: showNext,
    give_back: giveBack,
    key_panel: showKeyPanel,
    voice_used: showVoiceName,
    voice_panel: showVoicePanel,
  };

  function receive(events) {
    for (const event of events) {
      try {
        if (Object.hasOwn(actions, event.type)) actions[event.type](event);
      } catch (error) {
        // One event that goes wrong mustn't take the others with it.
        reportError(error);
      }
    }
    follow();
  }

  // What the owner does

  function connectControls() {
    const clicks = {
      // The second half of a double click would send the same words again if Python hasn't taken them yet.
      send: event => event.detail < 2 && send(),
      ring: speakUp,
      stop: () => ask("stop"),
      new: () => ask("new_conversation"),
      mic: () => ask("set_mic", get("mic").dataset.is !== "on"),
      voice: () => ask("set_voice", get("voice").dataset.is !== "on"),
      "card-yes": event => answer("yes", event),
      "card-remember": event => answer(card?.remember, event),
      "card-no": () => answer("no"),
      "countdown-stop": () => ask("stop_power"),
      "key-open": () => ask("open_key_page"),
      "key-save": saveKey,
      "voice-name": () => ask("open_voice_panel"),
      "voice-open": () => ask("open_voice_page", "key"),
      "voice-save": saveVoiceKey,
      "voice-library": () => ask("open_voice_page", "library"),
      "voice-change": askForOtherKey,
      "voice-built-in": () => ask("use_built_in_voice"),
      "voice-done": () => ask("close_voice_panel"),
    };
    for (const id in clicks) get(id).addEventListener("click", clicks[id]);

    get("input").addEventListener("keydown", event => {
      if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
      event.preventDefault();
      if (!event.repeat) send();
    });
    for (const [id, save] of [["key-input", saveKey], ["voice-key", saveVoiceKey]]) {
      get(id).addEventListener("keydown", event => {
        if (event.key === "Enter") save();
      });
    }
    document.addEventListener("keydown", useShortcut);
    addEventListener("focus", () => { inFrontSince = performance.now(); });
    get("card-body").addEventListener("scroll", showMoreBelow);
    const sizes = new ResizeObserver(follow);
    for (const box of [log, get("steps"), get("card-body")]) sizes.observe(box);

    // The browser would open a file or a link that is dropped here in the place of this page.
    for (const kind of ["dragover", "drop"]) {
      addEventListener(kind, event => {
        event.preventDefault();
        event.dataTransfer.dropEffect = "none";
      }, true);
    }
  }

  function useShortcut(event) {
    if (!get("key-panel").hidden) return;
    if (!get("voice-panel").hidden) {
      if (event.key === "Escape") ask("close_voice_panel");
      return;
    }
    const isPlain = !event.ctrlKey && !event.altKey && !event.metaKey;
    const letter = event.ctrlKey && !event.altKey && !event.shiftKey ? event.key.toLowerCase() : "";
    if (event.key === "Escape") card ? answer("no") : ask("stop");
    else if (letter === "n") ask("new_conversation");
    else if (letter === " ") speakUp(event);
    else if (letter === "m" && !get("mic").disabled) get("mic").click();
    else {
      // Whoever types without clicking into the input first means the input. A space presses buttons and scrolls.
      if (isPlain && event.key.length === 1 && event.key !== " ") get("input").focus();
      return;
    }
    event.preventDefault();
  }

  function connectPython() {
    ask("ready");
    body.dataset.ready = "1";
  }

  drawReactor();
  drawLevel();
  connectControls();
  watchStart();
  setInterval(() => {
    showCardTime();
    showCountdown();
    showRunningTimes();
  }, 250);
  window.jarvis = Object.freeze({receive});
  addEventListener("pywebviewready", connectPython, {once: true});
})();
