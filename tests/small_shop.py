"""A small shop as Claude would write it: its plan and the code of its parts, for tests without Claude."""
from __future__ import annotations

PLAN = '''@site
name: Lampwala
tagline: Handmade lamps from Jaipur
lang: en
locale: en-IN
currency: INR
like: Zomato, Swiggy
mark: lamp
@look
idea: Warm pools of light on a dark wall. Every lamp glows when you touch it.
bg: #14110e
surface: #1f1a15
ink: #fbf3e6
muted: #b5a894
brand: #ffb21a
accent: #e2552b
display: bricolage-grotesque
weight: 700
body: figtree
ratio: 1.33
tracking: -0.03
radius: 6
button: pill
shadow: soft
density: normal
@menu
Lamps | #/shop
Story | #story
@pages
home | / | Lamps | sees the lamps
shop | /shop | All lamps | filters and buys
lamp | /lamp/:id | Lamp | looks at one lamp
@pictures
search: biryani
one | a lamp | normal
big | a room | wide
@data
lamps: id, name, price, kind
job | lamps | all lamps
@shared
app.card(lamp) -> html
app.cart store
@parts
header | all | header | logo, menu, cart button with count
hero | home | section | search over a wide picture
story | home | section | the story
list | shop | section | filter and cards
detail | lamp | section | one lamp
footer | all | footer | small print
cart | all | dialog | drawer with the cart
@tries
buy: open "/shop"; click "Add"; see "1 item"
@ready
en: You can filter lamps and put them in the cart.
hi: आप लैंप छाँट सकते हैं और कार्ट में डाल सकते हैं।
'''
ANSWERS = {
"header": '''@@@ css
.header { position: sticky; top: 0; z-index: 10; background: var(--bg); border-bottom: 1px solid var(--line); }
.header-in { padding-block: 14px; }
.header-name { font: var(--display-weight) var(--text-l) var(--font-display); }
@@@ html
<div class="wrap between header-in"><a class="header-name" href="#/">Lampwala</a><nav class="row" style="--gap:22px"><a href="#/shop">Lamps</a><a href="#story">Story</a>
<button class="icon-btn" aria-label="Cart" data-open="cart"><i data-icon="shopping-bag"></i><span class="count" hidden>0</span></button></nav></div>
@@@ js
app.cart.on((cart) => { const n = cart.length; const c = $(".count", root); c.textContent = n; c.hidden = !n; });
@@@ end''',
"hero": '''@@@ css
.hero { position: relative; min-height: 70vh; display: grid; align-items: end; overflow: hidden; }
.hero-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; opacity: .5; }
.hero-in { position: relative; padding-block: var(--s8); }
.hero h1 { font-size: var(--text-4xl); }
@@@ html
<img class="hero-img" src="images/big.jpg" alt="A room with a lamp">
<div class="wrap hero-in stack"><h1>Light for long evenings</h1>
<form class="row" id="hero-form"><label class="field"><span>Find a lamp</span><span class="with-icon"><i data-icon="search"></i><input name="q" required placeholder="brass, reading"></span></label><button class="btn big">Search</button></form>
<p class="muted">Six lamps, made by hand in Jaipur.</p></div>
@@@ js
onSubmit($("#hero-form", root), ({ q }) => go("/shop", { q }));
@@@ end''',
"story": '''@@@ css
.story { background: var(--sunken); }
@@@ html
<div class="wrap section" id="story"><h2>Made by four people</h2><p class="prose">Every lamp takes two days. We cut the brass, solder it and test it for a night.</p>
<details class="fold"><summary>How long does delivery take?</summary><p>Three to five days.</p></details></div>
@@@ end''',
"list": '''@@@ css
.list-cards { margin-top: var(--s5); }
@@@ html
<div class="wrap section"><h1>All lamps</h1><div class="row"><button class="chip" data-kind="table">Table</button><button class="chip" data-kind="floor">Floor</button></div><div class="grid list-cards" style="--min:220px"></div></div>
@@@ js
onPage("shop", ({ query }) => {
  const some = DATA.lamps.filter((l) => (!query.kind || l.kind === query.kind) && matches(query.q || "", l.name));
  $$(".chip", root).forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.kind === query.kind)));
  fill($(".list-cards", root), some.length ? some.map(app.card) : html`<div class="empty"><i data-icon="lamp"></i><h3>No lamp fits</h3><button class="btn" data-clear>Show all</button></div>`);
});
on(root, "click", ".chip", (e, c) => setQuery({ kind: route.query.kind === c.dataset.kind ? "" : c.dataset.kind }));
on(root, "click", "[data-clear]", () => go("/shop"));
@@@ end''',
"detail": '''@@@ css
.detail-in { display: grid; gap: var(--s6); }
@@@ html
<div class="wrap section detail-in"></div>
@@@ js
onPage("lamp", ({ params }) => { const l = DATA.lamps.find((x) => x.id === params.id); if (!l) return go("/shop"); setTitle(l.name);
fill($(".detail-in", root), html`<h1>${l.name}</h1><div class="photo" style="--ratio:16/9"><img src="images/${l.image}.jpg" alt="${l.name}"></div><p>${money(l.price)}</p><button class="btn" data-add="${l.id}">Add</button>`); });
@@@ end''',
"footer": '''@@@ css
.footer { border-top: 1px solid var(--line); }
@@@ html
<div class="wrap section"><p>Lampwala, Jaipur</p><a href="https://instagram.com"><i data-icon="instagram"></i> Instagram</a></div>
@@@ end''',
"cart": '''@@@ css
.cart-line { padding: var(--s3) 0; border-bottom: 1px solid var(--line); }
@@@ html
<div class="panel-head"><h2>Cart</h2><button class="icon-btn" data-close aria-label="Close"><i data-icon="x"></i></button></div>
<div class="panel-body"><p class="cart-count"></p><div class="cart-lines"></div></div>
<div class="panel-foot"><p class="notice" data-demo></p><button class="btn wide" data-order>Order</button></div>
@@@ js
app.cart.on((cart) => { $(".cart-count", root).textContent = cart.length === 1 ? "1 item" : `${cart.length} items`;
fill($(".cart-lines", root), cart.map((id) => { const l = DATA.lamps.find((x) => x.id === id); return html`<div class="cart-line between"><span>${l.name}</span><b>${money(l.price)}</b></div>`; })); });
on(root, "click", "[data-order]", () => { app.cart.set([]); closePanel("cart"); toast("Ordered"); });
@@@ end''',
"shared": '''@@@ css
.app-card { overflow: hidden; }
@@@ js
app.cart = store("cart", []);
app.card = (l) => html`<article class="card" data-key="${l.id}"><div class="photo" style="--ratio:4/3"><img src="images/${l.image}.jpg" alt="${l.name}" loading="lazy"></div><div class="pad stack"><h3><a class="link" href="${linkTo(`/lamp/${l.id}`)}">${l.name}</a></h3><div class="between"><b>${money(l.price)}</b><button class="btn small" data-add="${l.id}">Add</button></div></div></article>`;
on(document, "click", "[data-add]", (e, b) => { app.cart.set((c) => [...c, b.dataset.add]); openPanel("cart"); });
@@@ end''',
"lamps": '''@@@ js
DATA.lamps = [
{ id: "arc", name: "Brass Arc", price: 3490, kind: "floor", image: "one" },
{ id: "cup", name: "Reading Cup", price: 1290, kind: "table", image: "one" },
{ id: "moon", name: "Paper Moon", price: 1890, kind: "table", image: "big" },
{ id: "reed", name: "Reed Tower", price: 4250, kind: "floor", image: "one" },
];
@@@ end''',
}
