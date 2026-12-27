// Finds its way about WhatsApp Web, with the help of page.js. Everything that depends on how that page is built stands here.
// The page changes often and speaks the language of the phone. So there are several ways to each thing: what its builders
// call it, then its icon, its role and place, and only then what it says.
(() => {
  "use strict";
  if (globalThis.whatsapp) return;
  const {tidy, numberOf, nodeOf, pointOf, lies, areaOf} = jarvis;

  const LIST = ["#pane-side", '[data-testid="chat-list"]', '#side [role="grid"]', '#side [role="list"]'];
  const CODE = ["[data-ref] canvas", '[data-testid="qrcode"]', 'canvas[aria-label*="scan" i]', 'canvas[aria-label*="QR" i]', '[data-testid="link-device-phone-number-code-screen"]'];
  const OLD_CODE = ["[data-ref] button", '[data-testid="qr-reload"]', '[data-icon="refresh-large"]', '[data-icon="ic-refresh"]'];
  const SEARCH = [
    '[data-testid="chat-list-search"]', '[data-testid="chat-list-search-container"] :is(input,[contenteditable="true"])',
    '#side :is(input[type="text"],input[type="search"],input:not([type]),[contenteditable="true"],[role="textbox"])', '[contenteditable="true"][data-tab="3"]',
  ];
  const MAIN = ['[data-testid="conversation-panel-wrapper"]', "div#main"];
  const HEADER = ['[data-testid="conversation-header"]', '[data-testid="conversation-info-header"]', "header"];
  const TITLE = ['[data-testid="conversation-info-header-chat-title"]', "span[title]", 'span[dir="auto"]'];
  const BOX = [
    '[data-testid="conversation-compose-box-input"]', 'footer [contenteditable="true"][role="textbox"]', 'footer [contenteditable="true"]',
    '[contenteditable="true"][data-tab="10"]', '[data-lexical-editor="true"]',
  ];
  const DIALOG = ['[role="dialog"]', '[data-testid="confirm-popup"]', '[data-animate-modal-popup="true"]'];
  const MENU_ITEMS = '[role="menuitem"],[data-testid^="mi-"],li[data-animate-dropdown-item="true"],[role="application"] li';
  const VIEWER = ['[data-testid="media-viewer-modal"]', '[data-animate-media-viewer="true"]'];

  // What an icon is called: in data-icon, data-testid, or the title of its drawing.
  const ICONS = {
    send: /^(?:wds-ic-send-filled|ic-send-filled|ic-send|send|compose-btn-send|send-light)$/,
    voice: /^(?:ptt|mic|ic-mic|wds-ic-mic|ic-mic-filled|wds-ic-mic-filled|ptt-ready-btn)$/,
    attach: /^(?:plus-rounded|ic-add|plus|clip|attach-menu-plus|wds-ic-plus|conversation-clip)$/,
    download: /^(?:download|ic-download|wds-ic-download|mi-msg-download|media-viewer-download|audio-download|media-download|document-download|ic-download-filled)$/,
    menu: /^(?:down-context|ic-chevron-down-menu|down|context|wds-ic-chevron-down|ic-chevron-down)$/,
    photos: /^(?:mi-attach-media|ic-filter-filled|media-filled-refreshed|attach-image|image-refreshed|ic-photo-library|wds-ic-image-filled)$/,
    document: /^(?:mi-attach-document|ic-description-filled|ic-description|document-filled-refreshed|attach-document|wds-ic-document-filled|document)$/,
    close: /^(?:x|x-viewer|ic-close|wds-ic-close|x-alt)$/,
  };
  // The last way to a button. English and the languages of India.
  const SAYS = {
    send: /^(?:send|भेजें|भेजो|भेजिए|भेजा|पाठवा|મોકલો|ਭੇਜੋ|পাঠান|அனுப்பு|పంపు|పంపండి|ಕಳುಹಿಸಿ|അയയ്ക്കുക|بھیجیں)$/i,
    attach: /^(?:attach|अटैच करें|अटैच करा|संलग्न करें)$/i,
    download: /^(?:download|save as…?|डाउनलोड(?: करें| करा)?|ડાઉનલોડ(?: કરો)?|ਡਾਊਨਲੋਡ(?: ਕਰੋ)?|ডাউনলোড(?: করুন)?|பதிவிறக்கு|డౌన్‌లోడ్(?: చేయి| చేయండి)?|ಡೌನ್‌ಲೋಡ್(?: ಮಾಡಿ)?|ഡൗൺലോഡ്(?: ചെയ്യുക)?|ڈاؤن لوڈ(?: کریں)?)$/i,
    photos: /photo|फ़ोटो|फोटो|ફોટો|ਫੋਟੋ|ফটো|புகைப்பட|ఫోటో|ಫೋಟೋ|ഫോട്ടോ/i,
    document: /^(?:document|file|डॉक्यूमेंट|दस्तावेज़?|દસ્તાવેજ|ਦਸਤਾਵੇਜ਼|ডকুমেন্ট|ஆவணம்|పత్రం|ಡಾಕ್ಯುಮೆಂಟ್|ഡോക്യുമെന്റ്)$/i,
    here: /use here|यहाँ इस्तेमाल|यहां इस्तेमाल|यहाँ उपयोग|यहां उपयोग|येथे वापरा/i,
    messages: /^(?:messages|संदेश|मैसेज|मेसेज|संदेश आणि|સંદેશા|મેસેજ|ਸੁਨੇਹੇ|ਮੈਸੇਜ|মেসেজ|செய்திகள்|మెసేజ్‌లు|ಸಂದೇಶಗಳು|സന്ദേശങ്ങൾ)$/i,
  };
  const TICKS = [
    ["waiting", /^(?:msg-time|msg-wait|msg-clock|status-time|status-pending|wds-ic-pending|wds-ic-schedule|ic-schedule)$/],
    ["not sent", /^(?:msg-error|error|status-error|wds-ic-error|ic-error)$/],
    ["delivered", /^(?:msg-dblcheck|msg-dblcheck-ack|status-dblcheck|wds-ic-read|wds-ic-delivered|ic-done-all)$/],
    ["sent", /^(?:msg-check|status-check|wds-ic-sent|ic-done)$/],
  ];
  const TICKS_SAY = [
    ["waiting", /^(?:pending|sending|लंबित|भेजा जा रहा है)$/i], ["delivered", /^(?:delivered|read|डिलीवर हो गया|डिलीवर किया गया|पढ़ा गया|पढ़ लिया|पहुँच गया)$/i], ["sent", /^(?:sent|भेजा गया|भेज दिया)$/i],
  ];
  const TIME = /(?:[^\d\s:]{1,12}\s)?\d{1,2}[:.]\d{2}(?:\s?[ap]\.?\s?m\.?)?/gi;
  // The last one, because the length of a video or a voice message stands before it.
  const timeIn = (text) => [...text.matchAll(TIME)].at(-1)?.[0] ?? "";

  const seen = (element) => element.checkVisibility({visibilityProperty: true}) && element.getClientRects().length > 0;
  const all = (ways, within = document) => {
    for (const way of ways) {
      const found = [...within.querySelectorAll(way)].filter(seen);
      if (found.length) return found;
    }
    return [];
  };
  const first = (ways, within = document) => all(ways, within)[0] ?? null;
  const main = () => MAIN.map((way) => document.querySelector(way)).find((one) => one && seen(one) && one.childElementCount) ?? null;
  const button = (element) => element?.closest('button,[role="button"],[role="menuitem"],li,a') ?? element;

  function called(element) {
    const names = [element.getAttribute("data-icon"), element.getAttribute("data-testid")];
    if (element.tagName === "svg") names.push(element.querySelector(":scope > title")?.textContent);
    return names.filter(Boolean).map((name) => name.trim());
  }

  function withIcon(kind, within) {
    return [...within.querySelectorAll("[data-icon],[data-testid],svg")].find((one) => called(one).some((name) => ICONS[kind].test(name)) && seen(one)) ?? null;
  }

  function saying(kind, within, what = 'button,[role="button"],[role="menuitem"],li') {
    return [...within.querySelectorAll(what)].find((one) => seen(one) && (SAYS[kind].test(tidy(one.getAttribute("aria-label"))) || SAYS[kind].test(tidy(one.innerText)))) ?? null;
  }

  // Texts. WhatsApp draws emojis as pictures, and puts characters behind them that nobody can type.
  function written(node, isLeft = () => false) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || isLeft(node)) return "";
    if (node.tagName === "IMG") return node.getAttribute("data-plain-text") || node.alt || "";
    if (node.tagName === "BR") return "\n";
    if (node.tagName === "svg" || node.tagName === "STYLE") return "";
    const inner = [...node.childNodes].map((child) => written(child, isLeft)).join("");
    return node.tagName === "P" || node.tagName === "DIV" ? `${inner}\n` : inner;
  }
  const clean = (text) => text.normalize("NFC").replace(/[\uE000-\uF8FF\u200B\u200E\u200F\u2060\uFEFF]/g, "").replace(/[\u00A0\u202F\u2007]/g, " ");
  const read = (node, isLeft) => clean(written(node, isLeft)).replace(/[ \t]+/g, " ").replace(/\s*\n\s*$/, "").trim();
  const line = (node) => tidy(read(node));

  // Whether it is ready

  function dialog() {
    const box = all(DIALOG).filter((one) => !main()?.contains(one) || one.getAttribute("aria-modal") === "true").at(-1);
    if (!box || box.querySelector('[role="menu"]')) return null;
    const buttons = [...box.querySelectorAll('button,[role="button"]')].filter(seen);
    return buttons.length || line(box) ? {box, buttons} : null;
  }

  function state() {
    const list = first(LIST), asked = dialog();
    if (asked && !list && !first(CODE)) return "asks";
    if (list) return asked ? "asks" : "ready";
    if (first(CODE) || first(OLD_CODE)) return first(OLD_CODE) ? "old code" : "code";
    // "WhatsApp works with ...", with links to other browsers
    return document.querySelector('a[href*="google.com/chrome"],a[href*="mozilla.org"]') ? "refused" : "loading";
  }

  function answer() {
    // For a dialog that nobody has asked for: news, or that WhatsApp is open in another browser. What to press, 0 for Escape.
    const asked = dialog();
    if (!asked) return null;
    const {box, buttons} = asked, text = line(box).slice(0, 300);
    const goOn = first(['[data-testid="whats_new_continue_button"]'], box);
    const here = buttons.find((one) => SAYS.here.test(line(one)));
    if (goOn || here) return {press: numberOf(button(goOn ?? here)), text};
    if (!first(LIST)) return {press: buttons.length ? numberOf(first(['[data-testid="popup-controls-ok"]'], box) ?? buttons.at(-1)) : 0, text};
    const close = withIcon("close", box) ?? (buttons.length === 1 ? buttons[0] : null);
    return {press: close ? numberOf(button(close)) : 0, text};
  }

  // The list of chats, and what a search finds

  function rowsIn(list) {
    let rows = [...list.querySelectorAll('[role="row"],[role="listitem"]')];
    if (!rows.length) rows = [...list.querySelectorAll('[data-testid="cell-frame-container"]')];
    // They lie at their places without any order among themselves.
    return rows.filter((one) => seen(one) && !one.parentElement.closest('[role="row"],[role="listitem"]')).sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
  }

  function chat(row) {
    const cell = first(['[data-testid="cell-frame-title"]'], row);
    const named = (cell ?? row).querySelector("span[title]") ?? (cell ?? row).querySelector('[dir="auto"]');
    const name = tidy(clean(named?.getAttribute("title") || (named ? written(named) : cell ? written(cell) : "")));
    if (!name) return null;
    const under = first(['[data-testid="cell-frame-sub-title"]', '[data-testid="cell-frame-secondary"]', '[data-testid="last-msg-status"]'], row);
    const badge = [...row.querySelectorAll('[data-testid="icon-unread-count"],[aria-label]')].find((one) => !one.childElementCount && /^\p{Nd}{1,4}$/u.test(tidy(one.textContent)));
    const others = [...row.querySelectorAll('[dir="auto"],[dir="ltr"],span')].filter((one) => !one.childElementCount && one !== named && one !== badge && !named.contains(one) && tidy(one.textContent));
    const when = first(['[data-testid="cell-frame-primary-detail"]'], row) ?? others.find((one) => one.getBoundingClientRect().top < named.getBoundingClientRect().bottom && one.getBoundingClientRect().left > named.getBoundingClientRect().left);
    const said = under ? line(under) : tidy(others.filter((one) => one !== when).map((one) => line(one)).join(" "));
    return {number: numberOf(row), name, said: said.slice(0, 300), when: when ? line(when) : "", unread: badge ? Number([...tidy(badge.textContent)].map((digit) => digitOf(digit)).join("")) : 0};
  }

  function digitOf(char) {
    if (/\d/.test(char)) return char;
    // Every script has its ten digits in a row.
    let zero = char.codePointAt(0);
    while (/\p{Nd}/u.test(String.fromCodePoint(zero - 1)) && char.codePointAt(0) - zero < 9) zero--;
    return char.codePointAt(0) - zero;
  }

  function chats() {
    // is: "chat", or "message" for the places inside chats that a search finds too.
    const list = first(LIST);
    if (!list) return null;
    const found = [], wanted = tidy(searched()).toLowerCase();
    let part = [], isOfMessages = false;
    const close = () => {
      const inText = part.some((one) => wanted && !one.name.toLowerCase().includes(wanted) && one.said.toLowerCase().includes(wanted));
      for (const one of part) found.push({...one, is: isOfMessages || inText ? "message" : "chat"});
      part = [];
    };
    for (const row of rowsIn(list)) {
      const one = chat(row);
      const isHeading = !one || (!first(['[data-testid="cell-frame-container"]', "img", '[data-icon^="default-"]', '[role="gridcell"]'], row) && !one.said && !one.when);
      if (isHeading) {
        close();
        isOfMessages = SAYS.messages.test(line(row));
      } else part.push(one);
    }
    close();
    return found;
  }

  const searchBox = () => first(SEARCH) ?? all(['[role="textbox"]', 'input[type="text"]']).find((one) => !main()?.contains(one) && !dialog()?.box.contains(one)) ?? null;
  const searched = () => { const box = searchBox(); return box ? (box.value ?? clean(written(box))) : ""; };

  function scrollList(to) {
    let one = first(LIST);
    while (one && one.scrollHeight <= one.clientHeight + 8) one = one.parentElement;
    if (!one) return false;
    const before = one.scrollTop;
    one.scrollTop = to === "top" ? 0 : before + one.clientHeight * 0.8;
    return one.scrollTop !== before;
  }

  // The chat that is open

  function open() {
    const here = main(), bar = here && first(HEADER, here), title = bar && first(TITLE, bar);
    if (!title) return null;
    return {name: tidy(clean(title.getAttribute("title") || written(title, (one) => one.getAttribute("data-testid") === "you-label")))};
  }

  const box = () => { const here = main(); return here ? first(BOX, here) : null; };

  function draft() {
    const field = box();
    return field ? {number: numberOf(field), text: clean(typeof field.value === "string" ? field.value : written(field)).replace(/\n$/, "")} : null;
  }

  function sender() {
    // Where the text stands. While nothing is written there, the button is the one for a voice message.
    const here = box()?.closest("footer") ?? main();
    if (!here) return 0;
    const found = withIcon("send", here) ?? saying("send", here) ?? [...here.querySelectorAll('button[data-tab="11"]')].find((one) => seen(one) && !withIcon("voice", one));
    return found ? numberOf(button(found)) : 0;
  }

  function rowsOfChat() {
    const here = main();
    if (!here) return [];
    let rows = [...here.querySelectorAll('[role="row"]')].filter((one) => !one.closest('[role="grid"]'));
    if (!rows.length) rows = [...here.querySelectorAll("[data-id]")].filter((one) => !one.parentElement.closest("[data-id]"));
    if (!rows.length) rows = [...here.querySelectorAll('[data-testid="msg-container"],.message-in,.message-out')];
    return rows.filter((one) => first(['[data-testid="msg-container"]', "[data-pre-plain-text]", '[data-testid="msg-meta"]', ".message-in", ".message-out", ".copyable-text"], one) || one.matches('[data-id],[data-testid="msg-container"],.message-in,.message-out') || timeIn(line(one).slice(-40)));
  }

  function tickOf(row) {
    const within = row.querySelector('[data-testid="msg-meta"]') ?? row;
    for (const one of within.querySelectorAll("[data-icon],[data-testid],svg,[aria-label]")) {
      const names = called(one), said = tidy(one.getAttribute("aria-label"));
      const found = TICKS_SAY.find(([, says]) => says.test(said)) ?? TICKS.find(([, is]) => names.some((name) => is.test(name)));
      if (found) return found[0];
    }
    return "";
  }

  const quoted = (one) => one.getAttribute("data-testid") === "quoted-message" || one.classList.contains("quoted-mention") || /quoted/i.test(one.getAttribute("aria-label") ?? "");
  // Pictures of what is answered and of links aren't what was sent.
  const isBeside = (one) => quoted(one) || one.tagName === "A" || one.getAttribute("data-testid") === "media-url-provider";

  function bubbleOf(row) {
    // With everything that was sent in it. The words alone aren't enough: a video has them only under it.
    return first(['[data-testid="msg-container"]', ".message-in", ".message-out"], row) ?? row;
  }

  function isMine(row, tick) {
    const near = (way) => row.matches(way) || row.querySelector(way) || row.closest(way);
    if (near(".message-out")) return true;
    if (near(".message-in")) return false;
    if (/^true_/.test(idOf(row)) || tick) return true;
    if (/^false_/.test(idOf(row))) return false;
    if (row.querySelector('[data-testid="tail-out"],[data-icon="tail-out"]')) return true;
    if (row.querySelector('[data-testid="tail-in"],[data-icon="tail-in"]')) return false;
    const inner = areaOf(first(['[data-testid="msg-container"]', ".copyable-text"], row) ?? bubbleOf(row)), outer = areaOf(row), isTurned = getComputedStyle(row).direction === "rtl";
    if (inner[2] - inner[0] > (outer[2] - outer[0]) * 0.9) return false;
    return (outer[2] - inner[2] < inner[0] - outer[0]) !== isTurned;
  }

  const idOf = (row) => row.getAttribute("data-id") || row.querySelector("[data-id]")?.getAttribute("data-id") || row.closest("[data-id]")?.getAttribute("data-id")
    || row.querySelector('[data-testid^="conv-msg-"]')?.getAttribute("data-testid").slice(9) || "";

  // A document comes before a voice message: the older page has the same arrow for getting either.
  const KINDS = [
    ["video", ['[data-testid="video-thumb"]', '[data-testid="media-play"]', '[data-icon="media-play"]', '[data-icon="msg-video"]', '[data-testid="msg-video"]', "video"]],
    ["document", ['[data-testid="document-thumb"]', '[data-testid="document-download"]', '[data-icon^="doc-"]', '[data-icon="document-pdf-icon"]', '[data-testid="document"]']],
    ["voice message", ['[data-testid="ptt-waveform"]', '[data-testid="ptt-play"]', '[data-icon="ptt-play"]', '[data-testid="audio-player"]', '[data-testid="audio-play"]', '[data-icon="audio-play"]', '[data-icon="audio-download"]', "audio"]],
    ["sticker", ['[data-testid="sticker"]']],
    ["place", ['[data-testid="location"]', 'a[href*="maps.google.com/maps?q="] img']],
    ["contact", ['[data-testid="vcard"]']],
    ["photo", ['[data-testid="image-thumb"]', 'img[src^="blob:"]']],
  ];

  function kindOf(bubble) {
    // What it is, where one can press it, and how many there are.
    if (bubble.querySelector('[data-icon*="recalled"],[data-testid*="recalled"]')) return ["deleted", null, 0];
    for (const [kind, ways] of KINDS) {
      for (const way of ways) {
        const found = [...bubble.querySelectorAll(way)].filter((one) => seen(one) && !upTo(one, bubble, isBeside));
        if (found.length) return [kind, found.at(-1), found.length];
      }
    }
    // Two pictures of the same place and size, one of them rough, make a photo. With a play button and a length it is a video.
    const photos = [...bubble.querySelectorAll('button,[role="button"]')].filter((one) => one.querySelectorAll("img").length > 1 && one.getBoundingClientRect().width > 80);
    if (photos.length) return ["photo", photos.at(-1), photos.length];
    const player = [...bubble.querySelectorAll('button,[role="button"]')].find((one) => one.querySelector('button,[role="button"]') && /^\d{1,2}:\d{2}$/.test(tidy(one.innerText).split(" ").at(-1)));
    return player ? ["video", player, 1] : ["", null, 0];
  }

  // The words for today, yesterday and the days of the week, in the language of the page
  function dayOf(text) {
    const language = document.documentElement.lang || navigator.language, said = tidy(text).toLowerCase(), today = new Date();
    if (!said || said.length > 40) return "";
    const on = (back) => { const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - back); return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((part) => String(part).padStart(2, "0")).join("-"); };
    for (const one of [language, "en", "hi"]) {
      try {
        const near = new Intl.RelativeTimeFormat(one, {numeric: "auto"}), week = new Intl.DateTimeFormat(one, {weekday: "long"});
        if (near.format(0, "day").toLowerCase() === said) return on(0);
        if (near.format(-1, "day").toLowerCase() === said) return on(1);
        for (let back = 2; back < 8; back++) if (week.format(new Date(today.getFullYear(), today.getMonth(), today.getDate() - back)).toLowerCase() === said) return on(back);
      } catch { /* a language that the browser doesn't know */ }
    }
    return inOrder(said);
  }

  function inOrder(text) {
    // 12/26/2026, 26.12.2026 or 2026-12-26 as the last of these
    const parts = /^(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})$/.exec(text)?.slice(1).map(Number);
    if (!parts) return "";
    const [a, b, c] = parts, year = (one) => (one < 100 ? one + 2000 : one);
    const isMonthFirst = new Intl.DateTimeFormat(document.documentElement.lang || "en").formatToParts().find((part) => /month|day/.test(part.type)).type === "month";
    const ways = a > 31 ? [[a, b, c]] : isMonthFirst ? [[year(c), a, b], [year(c), b, a]] : [[year(c), b, a], [year(c), a, b]];
    const found = ways.find(([y, m, d]) => m <= 12 && d <= 31 && new Date(y, m - 1, d) <= new Date()) ?? ways[0];
    return found.map((part) => String(part).padStart(2, "0")).join("-");
  }

  function headOf(row) {
    // "[10:32, 12/26/2026] Priya: ", which stands in the page for copying a message
    const [, when, author] = /^\s*\[([^\]]*)\]\s*(.*?):?\s*$/.exec(clean(row.querySelector("[data-pre-plain-text]")?.getAttribute("data-pre-plain-text") ?? "")) ?? [];
    if (!when) return null;
    const date = /\d{1,4}[./-]\d{1,2}[./-]\d{1,4}/.exec(when)?.[0] ?? "";
    return {author, day: inOrder(date), time: tidy(when.replace(date, "").replace(/^[\s,]+|[\s,]+$/g, ""))};
  }

  function messages() {
    // Oldest first, as they stand there. Without those that are out of the page's memory.
    const rows = rowsOfChat(), found = [];
    if (!rows.length) return found;
    const days = [...main().querySelectorAll("span,div")].filter((one) => !one.childElementCount && !rows.some((row) => row.contains(one)) && dayOf(one.textContent));
    let author = "", lastDay = "";
    for (const row of rows) {
      while (days.length && days[0].compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING) lastDay = dayOf(days.shift().textContent);
      const bubble = bubbleOf(row), tick = tickOf(row), mine = isMine(row, tick), [kind, , count] = kindOf(bubble), head = headOf(row);
      const parts = [...bubble.querySelectorAll('[data-testid="selectable-text"],.selectable-text')].filter((one) => seen(one) && !one.parentElement.closest('[data-testid="selectable-text"],.selectable-text') && !upTo(one, bubble, quoted));
      const whole = parts.length ? parts.map((one) => read(one)).join("\n") : "";
      const label = [...row.querySelectorAll('[data-testid="author"],[data-testid="msg-author"],span[aria-label$=":"]')].map((one) => tidy(clean(one.getAttribute("aria-label") || one.textContent)).replace(/:$/, "")).find(Boolean);
      const meta = row.querySelector('[data-testid="msg-meta"]');
      const time = head?.time || timeIn(line(meta ?? row).slice(meta ? 0 : -30));
      // In a group the name stands only over the first of several messages.
      if (mine) author = "";
      else author = (head?.author || label || author).replace(/^~\s*/, "");
      const file = kind === "document" ? tidy(clean((first(['[data-testid="document-thumb"]', '[role="button"][title]'], bubble) ?? bubble).innerText)).slice(0, 200) : "";
      found.push({
        number: numberOf(row), id: idOf(row), mine, author, text: (whole || (kind ? "" : read(bubble, (one) => one === meta || quoted(one)))).slice(0, 4000),
        kind, count, time: tidy(time), day: head?.day || lastDay, tick: mine ? tick : "", file,
        answers: tidy([...bubble.querySelectorAll('[data-testid="quoted-message"],.quoted-mention,[aria-label*="quoted" i]')].map((one) => read(one)).join(" ")).slice(0, 200),
      });
    }
    return found;
  }

  function upTo(node, end, is) {
    for (let one = node; one && one !== end; one = one.parentElement) if (is(one)) return true;
    return false;
  }

  function scroller() {
    let one = rowsOfChat()[0]?.parentElement;
    while (one && one !== document.body && !(one.scrollHeight > one.clientHeight + 8 && /auto|scroll|overlay/.test(getComputedStyle(one).overflowY))) one = one.parentElement;
    return one === document.body ? null : one;
  }

  function scrollChat(to) {
    // "end", or a page further up. Says whether it has moved.
    const one = scroller();
    if (!one) return false;
    const before = one.scrollTop;
    one.scrollTop = to === "end" ? one.scrollHeight : before - one.clientHeight * 0.85;
    return Math.abs(one.scrollTop - before) > 4;
  }

  function older() {
    // The button above the first message that gets older ones from the phone.
    const one = scroller(), top = rowsOfChat()[0];
    const found = one && top && [...one.querySelectorAll('button,[role="button"]')].find((each) => seen(each) && top.compareDocumentPosition(each) & Node.DOCUMENT_POSITION_PRECEDING && tidy(each.innerText).length > 20);
    return found ? numberOf(found) : 0;
  }

  // Files

  function menu() {
    // What stands in the menu that is open.
    return [...document.querySelectorAll(MENU_ITEMS)].filter(seen);
  }

  function attacher() {
    const here = box()?.closest("footer") ?? main();
    if (!here) return 0;
    const found = withIcon("attach", here) ?? saying("attach", here) ?? here.querySelector('button,[role="button"]');
    return found ? numberOf(button(found)) : 0;
  }

  function entry(kind) {
    // An entry of the open menu: "photos", "document" or "download".
    const entries = menu();
    const found = entries.find((one) => [one, ...one.querySelectorAll("[data-icon],[data-testid],svg")].some((each) => called(each).some((name) => ICONS[kind].test(name))))
      ?? entries.find((one) => SAYS[kind].test(tidy(one.getAttribute("aria-label"))) || SAYS[kind].test(line(one)));
    return found ? numberOf(found) : 0;
  }

  function fileField(isMedia) {
    // The field behind the menu. The one for stickers takes pictures too, but no videos.
    const fields = [...document.querySelectorAll('input[type="file"]')], takes = (one) => one.accept || "*";
    const found = isMedia ? fields.find((one) => /video/.test(takes(one)) && /image/.test(takes(one))) : fields.find((one) => takes(one).includes("*") && !/image|video|audio/.test(takes(one)));
    return found ? numberOf(found) : 0;
  }

  const onTop = (element) => pointOf(element)?.covered === "";

  function preview() {
    // The file before it is sent, with a field for the text that goes with it.
    const here = first(['[data-testid="media-editor-canvas"]', '[data-testid="media-caption-input-container"]', '[data-testid="media-editor"]', '[data-testid="document-preview"]']);
    const footer = box()?.closest("footer");
    const send = [...document.querySelectorAll("[data-icon],[data-testid],svg")].filter((one) => called(one).some((name) => ICONS.send.test(name)) && seen(one) && !footer?.contains(one)).map(button).find(onTop)
      ?? [...document.querySelectorAll('button,[role="button"]')].find((one) => seen(one) && !footer?.contains(one) && SAYS.send.test(tidy(one.getAttribute("aria-label"))) && onTop(one));
    if (!send || (!here && !document.querySelector("canvas,img"))) return null;
    const captions = all(['[data-testid="media-caption-input-container"] [contenteditable="true"]', '[data-testid="media-caption-text-input"]', '[contenteditable="true"][role="textbox"]', '[contenteditable="true"]']);
    const caption = captions.find((one) => !footer?.contains(one) && !lies(one, first(["#side"]) ?? document.createElement("i")) && onTop(one));
    return {send: numberOf(send), caption: caption ? numberOf(caption) : 0, text: caption ? clean(written(caption)).replace(/\n$/, "") : ""};
  }

  function file(number) {
    // For a message with a file: what to press, and what the page holds of it already. body: where the mouse is over it.
    const row = nodeOf(number);
    if (!row) return null;
    const bubble = bubbleOf(row), [kind, thumb, count] = kindOf(bubble);
    const arrow = withIcon("download", bubble) ?? saying("download", bubble), chevron = withIcon("menu", bubble);
    const inner = [...bubble.querySelectorAll('video[src^="blob:"],audio[src^="blob:"],img[src^="blob:"]')].sort((a, b) => (b.naturalWidth || 1e6) - (a.naturalWidth || 1e6))[0];
    const body = first(['[data-testid="msg-container"]'], row) ?? thumb ?? first([".copyable-text"], row) ?? bubble;
    return {
      row: number, kind, count, body: numberOf(body), thumb: thumb ? numberOf(button(thumb) ?? thumb) : 0, arrow: arrow ? numberOf(button(arrow)) : 0,
      menu: chevron ? numberOf(button(chevron)) : 0, holds: inner?.src ?? "",
    };
  }

  function viewer() {
    const here = first(VIEWER);
    if (!here) return null;
    const arrow = withIcon("download", here) ?? saying("download", here), shown = [...here.querySelectorAll('video[src],img[src^="blob:"]')].filter(seen).sort((a, b) => areaSize(b) - areaSize(a))[0];
    return {arrow: arrow ? numberOf(button(arrow)) : 0, holds: shown?.src ?? ""};
  }
  const areaSize = (one) => { const box = one.getBoundingClientRect(); return box.width * box.height; };

  function trouble() {
    // A page that says it can't reach the phone or the internet.
    const found = first(['[data-testid="alert-computer"]', '[data-icon="alert-computer"]', '[data-testid="alert-phone"]', '[data-icon="alert-phone"]', '[data-testid="offline"]']);
    return found ? line(found.closest("[role=button],button,div") ?? found).slice(0, 200) : "";
  }

  globalThis.whatsapp = {
    state, answer, chats, scrollList, open, draft, sender, messages, scrollChat, older, attacher, entry, fileField, preview, file, viewer, trouble,
    search: () => { const box = searchBox(); return box ? {number: numberOf(box), text: tidy(searched())} : null; },
    nameAt: (number) => { const row = nodeOf(number); return (row && seen(row) && chat(row)?.name) || ""; },
    newCode: () => { const found = first(OLD_CODE); return found ? numberOf(button(found)) : 0; },
    unread: () => Number(/^\((\d+)\)/.exec(document.title)?.[1] ?? 0),
  };
})();
