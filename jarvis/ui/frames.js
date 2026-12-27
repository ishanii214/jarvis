// The edges of the boxes: thin bright lines with cut corners. They are worked out for the size a box has just now, so
// that they stay thin. Each kind gives back paths, and desk.css says how bright each of them is.

const EDGES = {
  panel: (w, h, r) => [
    ["plate", `M0 ${1.2 * r}L${1.2 * r} 0H${w - 2.6 * r}L${w - 2 * r} ${.6 * r}H${w}V${h - 1.2 * r}L${w - 1.2 * r} ${h}H${3 * r}L${2.4 * r} ${h - .6 * r}H0Z`],
    ["thick", `M0 ${4.4 * r}V${1.2 * r}L${1.2 * r} 0H${4.6 * r}M${w} ${h - 4 * r}V${h - 1.2 * r}L${w - 1.2 * r} ${h}H${w - 6.4 * r}`],
    ["fine", `M${w * .4} ${-.4 * r}H${w * .78}M${w + .4 * r} ${h * .3}V${h * .62}M${-.4 * r} ${h * .52}V${h * .8}M${.8 * r} ${2.5 * r}H${w - .8 * r}`],
    ["dots", `M${w - 2 * r} ${.2 * r}h${.4 * r}m${.4 * r} 0h${.4 * r}`],
  ],
  note: (w, h, r) => [
    ["plate", `M0 0H${w - 1 * r}L${w} ${1 * r}V${h - 2.6 * r}L${w - 1.4 * r} ${h - 1.7 * r}H${9.2 * r}L${7.6 * r} ${h}H0Z`],
    ["frame", `M${.5 * r} ${.5 * r}H${w - 1.2 * r}L${w - .5 * r} ${1.2 * r}V${h - 2.9 * r}L${w - 1.5 * r} ${h - 2.1 * r}H${.5 * r}Z`],
    ["thick", `M0 ${h * .3}V0H${w * .3}M${w} ${h * .45}V${h * .72}`],
    ["fine", `M${-.5 * r} ${h * .12}V${h * .5}M${.4 * r} ${h - .35 * r}H${7 * r}M${10 * r} ${h - 1.2 * r}H${w - 2 * r}`],
  ],
  tab: (w, h, r) => [
    ["plate", `M0 ${2.5 * r}H${w * .38}L${w * .38 + 2.3 * r} ${.2 * r}H${w - .8 * r}L${w} ${1 * r}V${h - 1.4 * r}L${w - 1.4 * r} ${h}H0Z`],
    ["thick", `M${w * .38 + 2.3 * r} ${.2 * r}H${w - .8 * r}L${w} ${1 * r}V${5 * r}M0 ${2.5 * r}H${3 * r}M${2 * r} ${h + .4 * r}H${w * .58}`],
    ["fine", `M${3.6 * r} ${2.1 * r}H${w * .37}M${w + .4 * r} ${h * .5}V${h * .8}`],
  ],
  search: (w, h, r) => [
    ["plate", `M0 0H${w - 1.6 * r}L${w} ${1 * r}V${h - .8 * r}L${w - .8 * r} ${h}H${w * .66}L${w * .66 - .7 * r} ${h - .5 * r}H0Z`],
    ["thick", `M0 ${1.8 * r}V0H${2.4 * r}M0 ${h - .5 * r}V${h - 2 * r}M${w * .66} ${h}H${w - .8 * r}L${w} ${h - .8 * r}V${h - 2.4 * r}`],
    ["fine", `M${3 * r} ${-.35 * r}H${w * .7}M${.6 * r} ${2.1 * r}H${w - .6 * r}`],
  ],
  photo: (w, h, r) => [
    ["thick", `M0 ${1.9 * r}H${w}M0 ${3.2 * r}V${h - .2 * r}`],
    ["fine", `M${w * .34} ${2.4 * r}H${w - 1 * r}M${-.4 * r} ${h * .4}V${h * .8}`],
    ["ring", `M${w - .55 * r} ${3 * r}a.55 .55 0 1 0 .01 0`],
  ],
};

function drawFrames() {
  const sizes = new ResizeObserver(entries => {
    for (const {target} of entries) drawFrame(target);
  });
  for (const box of document.querySelectorAll("[data-frame]")) {
    const edges = document.createElementNS(SVG, "svg");
    edges.setAttribute("class", "edges");
    edges.setAttribute("aria-hidden", "true");
    box.append(edges);
    sizes.observe(box);
  }
}

function drawFrame(box) {
  const edges = box.querySelector(".edges");
  const [width, height] = [box.clientWidth, box.clientHeight];
  if (!width || !height) return;
  const rem = parseFloat(getComputedStyle(root).fontSize);
  edges.setAttribute("viewBox", `0 0 ${width} ${height}`);
  edges.replaceChildren();
  for (const [kind, d] of EDGES[box.dataset.frame](width, height, rem)) shape(edges, "path", {d}, kind);
}
