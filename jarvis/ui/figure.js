// The armoured figure: a hologram that turns, from the crown to the middle of the thighs. The page calls paint, nothing
// here has a clock. Everything is measured in heads: the crown lies at 8, the chin at 7, the hips at 4.4. x points to its
// left arm, y up, z to where it looks.

function makeFigure(canvas) {
  const TAU = 2 * Math.PI;
  const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
  const mix = (a, b, share) => a + (b - a) * share;
  const less = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const unit = a => {
    const length = Math.hypot(...a) || 1;
    return [a[0] / length, a[1] / length, a[2] / length];
  };

  // ---- The body: cross-sections along a way, each a superellipse

  function through(rows) {
    // A smooth curve through rows of numbers. The first number says where on the way a row lies.
    const slopes = rows.map((row, n) => {
      const [before, after] = [rows[Math.max(n - 1, 0)], rows[Math.min(n + 1, rows.length - 1)]];
      return row.map((_, k) => (after[k] - before[k]) / (after[0] - before[0]));
    });
    return way => {
      let n = 0;
      while (n < rows.length - 2 && way > rows[n + 1][0]) n++;
      const [a, b] = [rows[n], rows[n + 1]];
      const length = b[0] - a[0];
      const s = clamp((way - a[0]) / length, 0, 1);
      const [s2, s3] = [s * s, s * s * s];
      const [from, to] = [2 * s3 - 3 * s2 + 1, 3 * s2 - 2 * s3];
      const [out, into] = [(s3 - 2 * s2 + s) * length, (s3 - s2) * length];
      return a.map((value, k) => from * value + to * b[k] + out * slopes[n][k] + into * slopes[n + 1][k]);
    };
  }

  // Rows: way, middle x y z, half axes outside inside front back, squareness in front and behind. An angle of 0 is in
  // front, a quarter turn outside. The sections of a limb stand across its way, those of the trunk lie flat.
  function part(rows, isLimb, relief = () => 0) {
    const at = through(rows);
    const known = new Map();
    const section = way => {
      let found = known.get(way);
      if (!found) {
        const [, x, y, z, ...axes] = at(way);
        let [side, front] = [[1, 0, 0], [0, 0, 1]];
        if (isLimb) {
          const [a, b] = [at(way - .03), at(way + .03)];
          const along = unit([b[1] - a[1], b[2] - a[2], b[3] - a[3]]);
          front = unit([-along[0] * along[2], -along[1] * along[2], 1 - along[2] * along[2]]);
          side = cross(front, along);
        }
        known.set(way, found = {middle: [x, y, z], axes, side, front});
      }
      return found;
    };
    const place = (angle, way) => {
      const {middle, axes, side, front} = section(way);
      const [s, c] = [Math.sin(angle), Math.cos(angle)];
      const square = c > 0 ? axes[4] : axes[5];
      const reach = (Math.abs(s) ** square + Math.abs(c) ** square) ** (-1 / square) + relief(angle, way);
      const [x, z] = [s * reach * (s > 0 ? axes[0] : axes[1]), c * reach * (c > 0 ? axes[2] : axes[3])];
      return [0, 1, 2].map(k => middle[k] + side[k] * x + front[k] * z);
    };
    place.section = section;
    place.front = (x, y, lift, isBehind) => {
      // The place with this x and y as one sees it from the front, or from behind. Only for parts that stand upright.
      let [low, high] = [rows[0][0], rows.at(-1)[0]];
      for (let n = 0; n < 24; n++) {
        const way = (low + high) / 2;
        if (at(way)[2] < y) low = way;
        else high = way;
      }
      const {axes} = section(low);
      const share = clamp(x / axes[0], 0, 1);
      const square = isBehind ? axes[5] : axes[4];
      const angle = Math.atan2(share, (1 - share ** square) ** (1 / square));
      return [isBehind ? Math.PI - angle : angle, low, lift];
    };
    place.behind = (x, y, lift) => place.front(x, y, lift, true);
    place.side = (degrees, y, lift) => [degrees * TAU / 360, place.front(0, y)[1], lift];
    return place;
  }

  function raised(place, angle, way, lift) {
    const here = place(angle, way);
    if (!lift) return here;
    const step = .01;
    const [round, along] = [less(place(angle + step, way), here), less(place(angle, way + step), here)];
    const out = unit(cross(round, along));
    const sign = place.sign ??= Math.sign(dot(out, less(here, place(angle + Math.PI, way)))) || 1;
    return here.map((value, k) => value + out[k] * lift * sign);
  }

  // ---- What the pictures are drawn from: corners with their numbers, and triangles

  const SIZE = 15;
  const corners = [];
  const triangles = [];

  function sheet(points, style, mirrored) {
    // points[v][u] = {at, p, q}: a net of corners, whose normals are the mean of what lies around them
    const [high, wide] = [points.length, points[0].length];
    const normals = points.map(row => row.map(() => [0, 0, 0]));
    for (let v = 0; v < high - 1; v++) {
      for (let u = 0; u < wide - 1; u++) {
        const [a, b, c, d] = [points[v][u].at, points[v][u + 1].at, points[v + 1][u + 1].at, points[v + 1][u].at];
        const normal = cross(less(c, a), less(d, b));
        for (const [i, j] of [[v, u], [v, u + 1], [v + 1, u + 1], [v + 1, u]]) {
          for (let k = 0; k < 3; k++) normals[i][j][k] += normal[k];
        }
      }
    }
    if (style.isClosed) {
      for (const row of normals) {
        for (let k = 0; k < 3; k++) row[0][k] = row[wide - 1][k] = row[0][k] + row[wide - 1][k];
      }
    }
    for (const side of mirrored ? [1, -1] : [1]) {
      const first = corners.length / SIZE;
      points.forEach((row, v) => row.forEach(({at, p, q}, u) => {
        const n = unit(normals[v][u]);
        corners.push(at[0] * side, at[1], at[2], n[0] * side, n[1], n[2], p, q, ...style.lines, ...style.edges,
          style.contour, style.fill, style.kind);
      }));
      for (let v = 0; v < high - 1; v++) {
        for (let u = 0; u < wide - 1; u++) {
          const a = first + v * wide + u;
          triangles.push(a, a + 1, a + wide + 1, a, a + wide + 1, a + wide);
        }
      }
    }
  }

  const steps = (from, to, count) => Array.from({length: count + 1}, (_, n) => mix(from, to, n / count));
  const PLAIN = {lines: [1, 1], edges: [0, 0], contour: 0, fill: 0, kind: 0};

  function tube(place, from, to, count, style, mirrored) {
    const around = steps(0, TAU, style.around ?? 32);
    const points = steps(from, to, count).map(way => around.map(angle => ({
      at: raised(place, angle, way, style.lift ?? 0), p: angle / TAU, q: (way - from) / (to - from),
    })));
    sheet(points, {...PLAIN, ...style, isClosed: true}, mirrored);
  }

  function plate(place, net, style, mirrored = true) {
    // A plate on a part of the body. The net has rows from its lower to its upper edge, each from the inner to the outer
    // edge, with points of [angle, way, lift]. Its rim goes down into the body.
    const [wide, high] = [style.wide ?? 10, style.high ?? 10];
    const across = net.map(row => through(row.map(([angle, way, lift = style.lift], n) => [n / (row.length - 1), angle, way, lift])));
    const columns = [0, ...steps(0, 1, wide), 1].map(u => through(across.map((curve, n) => [n / (net.length - 1), ...curve(u).slice(1)])));
    const points = [0, ...steps(0, 1, high), 1].map((v, i) => columns.map((curve, j) => {
      const [, angle, way, lift] = curve(v);
      const [left, right, low, top] = [j === 0, j === wide + 2, i === 0, i === high + 2];
      const isRim = left || right || low || top;
      return {
        at: raised(place, angle, way, isRim ? style.depth ?? -.02 : lift),
        p: left ? -.05 : right ? 1.05 : j ? (j - 1) / wide : 0, q: low ? -.05 : top ? 1.05 : (i - 1) / high,
      };
    }));
    sheet(points, {...PLAIN, edges: [1, 1], ...style}, mirrored);
  }

  // From the middle to one side becomes from one side to the other
  const both = net => net.map(row => {
    const middle = row[0][0] > 1 ? Math.PI : 0;
    return [...row.slice(1).reverse().map(([angle, way, lift]) => [2 * middle - angle, way, lift]), ...row];
  });

  function wheel(place, angle, way, profile, style, mirrored) {
    // Round and flat on the body: rows of [radius, lift] from the outside to the middle
    const here = raised(place, angle, way, 0);
    const out = unit(less(raised(place, angle, way, .1), here));
    const side = unit(cross([0, 1, 0], out));
    const up = cross(out, side);
    const around = steps(0, TAU, style.around ?? 24);
    const points = profile.map(([radius, lift], n) => around.map(turn => ({
      at: [0, 1, 2].map(k => here[k] + out[k] * lift + radius * (side[k] * Math.cos(turn) + up[k] * Math.sin(turn))),
      p: turn / TAU, q: n / (profile.length - 1),
    })));
    sheet(points, {...PLAIN, ...style, isClosed: true}, mirrored);
  }

  function ball(middle, radii) {
    // For the shoulders: the angle goes from the front to the back, the way from the outside over the top to the neck
    return (angle, way) => [
      middle[0] + radii[0] * Math.cos(way) * Math.cos(angle), middle[1] + radii[1] * Math.sin(way) * Math.cos(angle),
      middle[2] + radii[2] * Math.sin(angle),
    ];
  }

  // ---- The body under the armour

  const trunk = part([
    [3.86, 0, 3.86, -.02, .06, .06, .16, .22, 2, 2],
    [4.05, 0, 4.05, -.02, .30, .30, .30, .38, 2.1, 2.1],
    [4.25, 0, 4.25, -.02, .56, .56, .39, .46, 2.2, 2.2],
    [4.5, 0, 4.5, -.02, .69, .69, .43, .46, 2.3, 2.3],
    [4.8, 0, 4.8, .00, .66, .66, .42, .40, 2.4, 2.3],
    [5.1, 0, 5.1, .02, .585, .585, .41, .35, 2.4, 2.3],
    [5.4, 0, 5.4, .02, .62, .62, .45, .38, 2.4, 2.3],
    [5.7, 0, 5.7, .01, .73, .73, .50, .45, 2.5, 2.4],
    [6.0, 0, 6.0, -.01, .83, .83, .54, .50, 2.5, 2.5],
    [6.25, 0, 6.25, -.03, .87, .87, .51, .51, 2.5, 2.5],
    [6.45, 0, 6.45, -.05, .84, .84, .42, .47, 2.4, 2.4],
    [6.6, 0, 6.6, -.07, .67, .67, .33, .40, 2.2, 2.2],
    [6.72, 0, 6.72, -.08, .47, .47, .28, .34, 2.1, 2.1],
    [6.85, 0, 6.85, -.08, .33, .33, .25, .29, 2, 2],
    [7.0, 0, 7.0, -.07, .265, .265, .24, .27, 2, 2],
    [7.25, 0, 7.25, -.04, .26, .26, .24, .26, 2, 2],
  ]);
  const head = part([
    [-.1, 0, 6.985, .20, -.08, -.08, -.10, -.10, 2, 2],
    [0, 0, 6.97, .17, 0, 0, 0, 0, 2, 2],
    [.1, 0, 6.985, .13, .13, .13, .16, .17, 2.3, 2],
    [.2, 0, 7.06, .06, .215, .215, .27, .26, 2.3, 2],
    [.35, 0, 7.22, .02, .29, .29, .345, .35, 2.4, 2.1],
    [.5, 0, 7.45, .01, .345, .345, .40, .44, 2.4, 2.2],
    [.65, 0, 7.66, -.01, .365, .365, .42, .47, 2.3, 2.2],
    [.8, 0, 7.86, -.03, .315, .315, .355, .40, 2.2, 2.1],
    [.92, 0, 7.99, -.05, .185, .185, .21, .24, 2.1, 2],
    [1, 0, 8.02, -.05, 0, 0, 0, 0, 2, 2],
    [1.08, 0, 7.99, -.05, -.185, -.185, -.21, -.24, 2, 2],
  ]);
  const arm = part([
    [-.06, .93, 6.62, -.04, -.1, -.1, -.1, -.1, 2, 2],
    [0, .94, 6.64, -.04, 0, 0, 0, 0, 2, 2],
    [.1, .96, 6.56, -.04, .25, .25, .25, .25, 2, 2],
    [.35, .99, 6.35, -.04, .345, .33, .345, .345, 2, 2],
    [.65, 1.03, 6.05, -.04, .335, .28, .33, .34, 2.1, 2.1],
    [.95, 1.09, 5.75, -.05, .285, .25, .30, .30, 2.1, 2.1],
    [1.25, 1.16, 5.45, -.06, .245, .23, .27, .26, 2.1, 2.1],
    [1.57, 1.235, 5.13, -.06, .21, .205, .225, .235, 2.2, 2.2],
    [1.85, 1.29, 4.86, -.02, .265, .215, .25, .24, 2.2, 2.2],
    [2.2, 1.345, 4.52, .05, .235, .195, .22, .21, 2.2, 2.2],
    [2.5, 1.385, 4.23, .11, .165, .155, .175, .17, 2.2, 2.2],
  ], true);
  const palm = part([
    [0, 1.385, 4.27, .10, .14, .13, .155, .15, 2.3, 2.3],
    [.12, 1.395, 4.15, .125, .13, .13, .18, .17, 2.5, 2.5],
    [.3, 1.405, 3.98, .16, .13, .12, .205, .20, 3, 3],
    [.43, 1.41, 3.85, .185, .11, .11, .19, .19, 3, 3],
    [.5, 1.41, 3.78, .20, 0, 0, 0, 0, 2.5, 2.5],
  ], true);
  const leg = part([
    [0, .38, 4.55, -.03, .30, .30, .38, .40, 2.1, 2.1],
    [.3, .40, 4.25, -.02, .39, .33, .43, .45, 2.1, 2.1],
    [.6, .43, 3.95, 0, .40, .35, .44, .44, 2.1, 2.1],
    [1, .455, 3.55, .02, .385, .345, .43, .41, 2.1, 2.1],
    [1.6, .485, 2.95, .03, .335, .315, .38, .365, 2.1, 2.1],
  ], true);
  const [ARM, LEG] = [{kind: 1}, {kind: 2}];
  const SUIT = {lines: [1, 12], contour: .28};

  tube(trunk, 3.88, 7.2, 60, {...SUIT, around: 48, lines: [1, 44]});
  tube(head, .02, .995, 24, SUIT);
  tube(arm, .01, 2.5, 40, {...SUIT, ...ARM, lines: [1, 34]}, true);
  tube(palm, 0, .5, 10, {...SUIT, ...ARM, lines: [1, 6]}, true);
  tube(leg, 0, 1.6, 24, {...SUIT, ...LEG, lines: [1, 20]}, true);

  // The hand: four fingers bent into a fist, and the thumb in front of them
  const inHand = (x, way, z) => {
    const {middle, side, front} = palm.section(way);
    return [0, 1, 2].map(k => middle[k] + side[k] * x + front[k] * z);
  };
  function finger(points, thick) {
    const rows = points.map(([x, way, z], n) => [n, ...inHand(x, way, z), thick, thick, thick, thick, 2.3, 2.3]);
    const end = rows.length - 1;
    const closed = [[-.35, ...rows[0].slice(1, 4), 0, 0, 0, 0, 2, 2], ...rows, [end + .35, ...rows[end].slice(1, 4), 0, 0, 0, 0, 2, 2]];
    tube(part(closed, true), -.34, end + .34, 14, {...ARM, around: 10, edges: [0, 0], fill: .05}, true);
  }
  for (const z of [-.152, -.052, .048, .148]) finger([[.10, .38, z], [.03, .52, z], [-.10, .47, z], [-.10, .34, z]], .056);
  finger([[-.06, .16, .19], [-.02, .30, .235], [.07, .41, .20]], .055);

  // ---- The armour

  const degrees = value => value * TAU / 360;
  const {front, behind, side} = trunk;

  // Chest
  plate(trunk, [
    [front(.055, 5.72, .07), front(.24, 5.72, .08), front(.46, 5.79, .07)],
    [front(.06, 5.92, .07), front(.42, 5.92, .08), front(.76, 6.0, .05)],
    [front(.19, 6.16, .05), front(.50, 6.17, .06), front(.82, 6.2, .04)],
    [front(.17, 6.39, .04), front(.48, 6.40, .04), front(.76, 6.42, .03)],
    [front(.24, 6.54, .02), front(.42, 6.56, .02), front(.60, 6.57, .02)],
  ], {lines: [6, 6], contour: .3, fill: .03, wide: 14, high: 16});
  wheel(trunk, 0, 6.16, [[.165, .0], [.16, .06], [.12, .075], [.105, .05], [.05, .045], [0, .05]], {lines: [12, 1], edges: [0, 1], contour: .5, fill: .25, kind: 3});

  // Abdomen
  for (let n = 0; n < 4; n++) {
    const top = 5.66 - n * .235;
    const [wide, low] = [.30 - n * .018, top - .215];
    plate(trunk, both([
      [front(0, low - .07), front(wide * .55, low - .035), front(wide - .01, low + .02)],
      [front(0, top - .07), front(wide * .55, top - .035), front(wide, top + .02)],
    ]), {lift: .035, lines: [4, 2], contour: .25, wide: 12, high: 4}, false);
  }
  for (let n = 0; n < 3; n++) {
    const low = 4.88 + n * .27;
    plate(trunk, [
      [front(.35, low - .03), side(70, low + .06), side(118, low + .10)],
      [front(.36 + n * .01, low + .20), side(70, low + .29), side(118, low + .33)],
    ], {lift: .035, lines: [4, 2], contour: .25, high: 4});
  }

  // Belt and hips
  plate(trunk, [
    [side(0, 4.42), side(45, 4.52), side(90, 4.60), side(135, 4.60), side(180, 4.56)],
    [side(0, 4.60), side(45, 4.68), side(90, 4.76), side(135, 4.77), side(180, 4.74)],
  ], {lift: .05, edges: [0, 1], lines: [12, 1], contour: .3, wide: 24, high: 3});
  plate(trunk, both([
    [front(0, 3.98), front(.05, 3.99), front(.08, 4.02)],
    [front(0, 4.18), front(.11, 4.21), front(.20, 4.27)],
    [front(0, 4.38), front(.16, 4.42), front(.32, 4.50)],
  ]), {lift: .04, lines: [4, 3], contour: .2}, false);
  plate(leg, [
    [[degrees(35), .62], [degrees(90), .72], [degrees(145), .62]],
    [[degrees(28), .30], [degrees(90), .32], [degrees(152), .30]],
    [[degrees(35), .12], [degrees(90), .08], [degrees(145), .12]],
  ], {...LEG, lift: .06, lines: [5, 3], contour: .25});
  plate(leg, [
    [[degrees(-42), 1.6], [0, 1.6], [degrees(48), 1.6]],
    [[degrees(-48), 1.1], [0, 1.1], [degrees(56), 1.1]],
    [[degrees(-30), .62], [0, .52], [degrees(40), .72]],
  ], {...LEG, lift: .04, lines: [7, 4], contour: .3});
  plate(leg, [
    [[degrees(62), 1.6], [degrees(95), 1.6], [degrees(130), 1.6]],
    [[degrees(66), .80], [degrees(95), .85], [degrees(136), .80]],
  ], {...LEG, lift: .035, lines: [4, 3], contour: .3});
  plate(leg, [
    [[degrees(144), 1.6], [degrees(180), 1.6], [degrees(222), 1.6]],
    [[degrees(150), .75], [degrees(180), .62], [degrees(225), .66]],
  ], {...LEG, lift: .035, lines: [6, 4], contour: .3});

  // Shoulders: plates that turn round one axle, like those of a crayfish
  const shoulder = ball([.99, 6.2, -.04], [.40, .42, .40]);
  for (const [low, high, lift] of [[-34, 6, .0], [-6, 34, .03], [26, 142, .065]]) {
    plate(shoulder, [low, (low + high) / 2, high].map(way => [78, 40, 0, -40, -78].map(angle => [degrees(angle), degrees(way), lift])),
      {...ARM, depth: lift - .06, lines: [1, high > 90 ? 4 : 2], contour: .3, wide: 18, high: high > 90 ? 14 : 5});
  }

  // Arms
  plate(arm, [
    [[degrees(-62), 1.34], [degrees(20), 1.38], [degrees(100), 1.40], [degrees(190), 1.36]],
    [[degrees(-62), .92], [degrees(20), .92], [degrees(100), .92], [degrees(190), .92]],
  ], {...ARM, lift: .035, lines: [8, 2], contour: .3, wide: 16, high: 6});
  wheel(arm, degrees(100), 1.57, [[.14, 0], [.13, .06], [.09, .07], [.04, .07], [0, .07]], {...ARM, edges: [0, 1], lines: [1, 2], contour: .5, fill: .05}, true);
  plate(arm, [
    [[degrees(-60), 2.40, .035], [degrees(20), 2.42, .035], [degrees(110), 2.42, .035], [degrees(215), 2.40, .035]],
    [[degrees(-60), 2.10, .04], [degrees(20), 2.10, .04], [degrees(110), 2.10, .05], [degrees(215), 2.10, .04]],
    [[degrees(-50), 1.84, .035], [degrees(20), 1.80, .05], [degrees(110), 1.68, .07], [degrees(205), 1.80, .04]],
  ], {...ARM, lines: [9, 4], contour: .3, wide: 18, high: 10});
  tube(arm, 2.42, 2.5, 2, {...ARM, lift: .035, edges: [0, 1], fill: .06}, true);
  plate(palm, [
    [[degrees(35), .42], [degrees(90), .43], [degrees(145), .42]],
    [[degrees(35), .10], [degrees(90), .08], [degrees(145), .10]],
  ], {...ARM, lift: .03, lines: [4, 2], contour: .3});

  // Back
  plate(trunk, [
    [behind(.10, 5.60), behind(.28, 5.62), behind(.50, 5.74)],
    [behind(.11, 5.95), behind(.45, 5.98), behind(.78, 6.06)],
    [behind(.12, 6.25), behind(.48, 6.27), behind(.82, 6.30)],
    [behind(.14, 6.52), behind(.38, 6.54), behind(.62, 6.56)],
  ], {lift: .05, lines: [6, 6], contour: .3, wide: 14, high: 14});
  for (let n = 0; n < 7; n++) {
    const low = 4.86 + n * .245;
    const wide = n < 3 ? .26 - n * .03 : .07;
    plate(trunk, both([
      [behind(0, low - .02), behind(wide / 2, low - .01), behind(wide, low + .02)],
      [behind(0, low + .19), behind(wide / 2, low + .20), behind(wide, low + .23)],
    ]), {lift: .045, lines: [4, 2], contour: .2, high: 4}, false);
  }

  // Collar
  plate(trunk, [
    [side(0, 6.44), side(45, 6.62), side(90, 6.70), side(135, 6.70), side(180, 6.66)],
    [side(0, 6.70), side(45, 6.80), side(90, 6.86), side(135, 6.88), side(180, 6.88)],
  ], {lift: .04, edges: [0, 1], lines: [10, 2], contour: .25, wide: 24, high: 4});

  // Helmet
  const face = head.front;
  const nape = head.behind;
  const temple = head.side;
  plate(head, both([
    [face(0, 7.545), face(.16, 7.575), temple(62, 7.62)],
    [face(0, 7.74), face(.11, 7.755), face(.21, 7.78)],
    [face(0, 7.95), face(.05, 7.95), face(.10, 7.95)],
  ]), {lift: .03, lines: [4, 4], contour: .25, wide: 12, high: 12}, false);
  plate(head, both([
    [face(0, 7.0), face(.07, 7.005), face(.12, 7.03)],
    [face(0, 7.22), face(.08, 7.24), face(.14, 7.28)],
    [face(0, 7.445), face(.10, 7.46), face(.19, 7.485)],
  ]), {lift: .03, lines: [2, 5], contour: .25, wide: 10, high: 10}, false);
  plate(head, both([
    [face(0, 7.465), face(.2, 7.495), temple(82, 7.56)],
    [face(0, 7.525), face(.2, 7.555), temple(82, 7.60)],
  ]), {lift: .012, fill: 1, edges: [1, 1], wide: 16, high: 3, kind: 4}, false);
  plate(head, [
    [face(.15, 7.05), temple(60, 7.12), temple(100, 7.20)],
    [face(.18, 7.27), temple(62, 7.32), temple(98, 7.36)],
    [face(.225, 7.49), temple(60, 7.52), temple(92, 7.545)],
  ], {lift: .025, lines: [4, 4], contour: .25});
  plate(head, [
    [temple(108, 7.22), temple(140, 7.12), temple(172, 7.10)],
    [temple(105, 7.45), temple(140, 7.42), temple(172, 7.42)],
    [temple(100, 7.60), temple(140, 7.62), temple(170, 7.66)],
  ], {lift: .025, lines: [4, 5], contour: .25});
  plate(head, [
    [temple(68, 7.65), temple(110, 7.65), temple(168, 7.70)],
    [temple(60, 7.80), temple(110, 7.81), temple(165, 7.84)],
    [temple(50, 7.95), temple(110, 7.96), temple(160, 7.96)],
  ], {lift: .02, lines: [5, 3], contour: .25});
  wheel(head, degrees(97), temple(97, 7.42)[1], [[.11, 0], [.10, .05], [.06, .06], [0, .055]], {edges: [0, 1], lines: [1, 2], contour: .5, fill: .08}, true);

  // ---- The camera

  const LOWEST = 2.98;
  const HIGHEST = 8.12;
  const DISTANCE = 15;
  const LOOKS_DOWN = .05;

  function camera(turn, width, height) {
    // From a place in the figure to the middle of the picture, in heads, and how far it is away
    const [s, c, t, d] = [Math.sin(turn), Math.cos(turn), Math.sin(LOOKS_DOWN), Math.cos(LOOKS_DOWN)];
    const middle = (LOWEST + HIGHEST) / 2;
    const scale = Math.min(height / (HIGHEST - LOWEST), width / 3.85);
    return {s, c, t, d, middle, scale};
  }

  // ---- The still picture, for a PC without WebGL: the same figure, worked out here

  let colours = {neon: [.12, .61, 1], spark: [.56, .89, 1], bright: [.95, 1, 1], dark: [.01, .02, .05]};

  function drawStill(turn, heart) {
    const brush = canvas.getContext("2d");
    if (!brush) return;
    const fine = 2;
    const [width, height] = [canvas.width * fine, canvas.height * fine];
    const {s, c, t, d, middle, scale} = camera(turn, width, height);
    const count = corners.length / SIZE;
    const [across, down, near, facing] = [0, 0, 0, 0].map(() => new Float32Array(count));
    for (let n = 0; n < count; n++) {
      const at = n * SIZE;
      const [px, py, pz] = [corners[at], corners[at + 1] - middle, corners[at + 2]];
      const [nx, ny, nz] = [corners[at + 3], corners[at + 4], corners[at + 5]];
      const [x, front] = [px * c + pz * s, pz * c - px * s];
      const [y, z] = [py * d - front * t, py * t + front * d];
      const [turnedX, turnedFront] = [nx * c + nz * s, nz * c - nx * s];
      const large = DISTANCE / (DISTANCE - z) * scale;
      across[n] = width / 2 + x * large;
      down[n] = height / 2 - y * large;
      near[n] = z;
      facing[n] = Math.abs((-x * turnedX - y * (ny * d - turnedFront * t) + (DISTANCE - z) * (ny * t + turnedFront * d))
        / Math.hypot(x, y, DISTANCE - z));
    }
    const depth = new Float32Array(width * height).fill(-99);
    const which = new Int32Array(width * height).fill(-1);
    for (let n = 0; n < triangles.length; n += 3) {
      const a = triangles[n], b = triangles[n + 1], e = triangles[n + 2];
      const ax = across[a], ay = down[a], bx = across[b] - ax, by = down[b] - ay, ex = across[e] - ax, ey = down[e] - ay;
      const area = bx * ey - ex * by;
      if (!area) continue;
      const left = Math.max(Math.ceil(ax + Math.min(0, bx, ex) - .5), 0);
      const right = Math.min(Math.floor(ax + Math.max(0, bx, ex) - .5), width - 1);
      const top = Math.max(Math.ceil(ay + Math.min(0, by, ey) - .5), 0);
      const bottom = Math.min(Math.floor(ay + Math.max(0, by, ey) - .5), height - 1);
      const za = near[a], zb = near[b] - za, ze = near[e] - za;
      for (let y = top; y <= bottom; y++) {
        const py = y + .5 - ay;
        for (let x = left; x <= right; x++) {
          const px = x + .5 - ax;
          const wb = (px * ey - ex * py) / area, we = (bx * py - px * by) / area;
          if (wb < 0 || we < 0 || wb + we > 1) continue;
          const z = za + zb * wb + ze * we, at = y * width + x;
          if (z <= depth[at]) continue;
          depth[at] = z;
          which[at] = n;
        }
      }
    }
    const {neon, spark, dark} = colours;
    const light = new Float32Array(width * height * 4);
    const net = (value, slope, many) => {
      slope *= many;
      const sharp = clamp(fine / 2 + .5 - Math.abs(value * many - Math.round(value * many)) / slope, 0, 1);
      return mix(sharp, Math.min(fine * slope, 1), clamp((slope - .15) / .25, 0, 1));
    };
    const border = (value, slope) => clamp(fine * .6 + .5 - Math.min(Math.abs(value), Math.abs(1 - value)) / slope, 0, 1);
    for (let y = 0, at = 0; y < height; y++) {
      for (let x = 0; x < width; x++, at++) {
        const n = which[at];
        if (n < 0) continue;
        const a = triangles[n], b = triangles[n + 1], e = triangles[n + 2];
        const ax = across[a], ay = down[a], bx = across[b] - ax, by = down[b] - ay, ex = across[e] - ax, ey = down[e] - ay;
        const area = bx * ey - ex * by;
        const px = x + .5 - ax, py = y + .5 - ay;
        const wb = (px * ey - ex * py) / area, we = (bx * py - px * by) / area;
        const ca = a * SIZE, cb = b * SIZE, ce = e * SIZE;
        const rim = (1 - clamp(facing[a] + (facing[b] - facing[a]) * wb + (facing[e] - facing[a]) * we, 0, 1)) ** 2.4;
        const pb = corners[cb + 6] - corners[ca + 6], pe = corners[ce + 6] - corners[ca + 6];
        const qb = corners[cb + 7] - corners[ca + 7], qe = corners[ce + 7] - corners[ca + 7];
        const p = corners[ca + 6] + pb * wb + pe * we, q = corners[ca + 7] + qb * wb + qe * we;
        const dp = Math.hypot(pb * ey - pe * by, pe * bx - pb * ex) / Math.abs(area) + 1e-6;
        const dq = Math.hypot(qb * ey - qe * by, qe * bx - qb * ex) / Math.abs(area) + 1e-6;
        const lines = Math.max(net(p, dp, corners[ca + 8]), net(q, dq, corners[ca + 9])) * corners[ca + 12];
        const edge = Math.max(border(p, dp) * corners[ca + 10], border(q, dq) * corners[ca + 11]);
        // What lies in front of something else has a line round it.
        const farthest = Math.min(x + fine < width ? depth[at + fine] : 9, x >= fine ? depth[at - fine] : 9,
          y + fine < height ? depth[at + fine * width] : 9, y >= fine ? depth[at - fine * width] : 9);
        const outline = clamp((depth[at] - farthest - .05) / .05, 0, 1);
        const high = corners[ca + 1] + (corners[cb + 1] - corners[ca + 1]) * wb + (corners[ce + 1] - corners[ca + 1]) * we;
        const fade = clamp((high - LOWEST - .06) / .5, 0, 1);
        const blue = corners[ca + 13] + .75 * rim + lines, white = edge + .9 * outline;
        for (let k = 0; k < 3; k++) light[at * 4 + k] = fade * Math.min(dark[k] + neon[k] * blue + spark[k] * white, 1);
        light[at * 4 + 3] = fade;
      }
    }
    const image = brush.createImageData(canvas.width, canvas.height);
    for (let y = 0; y < canvas.height; y++) {
      for (let x = 0; x < canvas.width; x++) {
        const from = (y * fine * width + x * fine) * 4, to = (y * canvas.width + x) * 4;
        const mean = k => (light[from + k] + light[from + 4 + k] + light[from + width * 4 + k] + light[from + width * 4 + 4 + k]) / 4;
        const alpha = mean(3);
        if (!alpha) continue;
        for (let k = 0; k < 3; k++) image.data[to + k] = mean(k) / alpha * 255;
        image.data[to + 3] = alpha * 255;
      }
    }
    brush.putImageData(image, 0, 0);
  }

  // ---- The picture on the graphics chip

  const LAYOUT = [["place", 3], ["normal", 3], ["net", 4], ["ink", 4], ["kind", 1]];

  const BODY_CORNERS = `
    attribute vec3 place, normal;
    attribute vec4 net, ink;
    attribute float kind;
    uniform vec4 turned;
    uniform vec2 lens;
    varying vec3 at, outward, eye;
    varying vec4 nets, inks;
    varying float kinds;
    vec3 turn(vec3 a) {
      vec2 level = vec2(a.x * turned.y + a.z * turned.x, a.z * turned.y - a.x * turned.x);
      return vec3(level.x, a.y * turned.w - level.y * turned.z, a.y * turned.z + level.y * turned.w);
    }
    void main() {
      vec3 here = turn(place - vec3(0., ${((LOWEST + HIGHEST) / 2).toFixed(3)}, 0.));
      at = place;
      outward = turn(normal);
      eye = vec3(0., 0., ${DISTANCE.toFixed(1)}) - here;
      nets = net;
      inks = ink;
      kinds = kind;
      float far = eye.z;
      gl_Position = vec4(here.xy * lens.xy, (far - ${DISTANCE.toFixed(1)}) * .4 * far, far);
    }`;

  const BODY_LIGHT = `
    #extension GL_OES_standard_derivatives : enable
    precision highp float;
    varying vec3 at, outward, eye;
    varying vec4 nets, inks;
    varying float kinds;
    uniform vec3 neon, spark, bright, dark;
    uniform vec4 life;      // heart, arms, legs, how wide a line is in points of this picture
    uniform vec2 wander;    // the height of the scanning line, and how far the rings have run
    float slope(float a) { return length(vec2(dFdx(a), dFdy(a))) + 1e-6; }
    float net(float a, float many) {
      float s = slope(a) * many;
      float away = abs(a * many - floor(a * many + .5)) / s;
      return mix(clamp(life.w * .5 + .5 - away, 0., 1.), min(life.w * s, 1.), smoothstep(.15, .4, s));
    }
    float border(float a) { return clamp(life.w * .6 + .5 - min(abs(a), abs(1. - a)) / slope(a), 0., 1.); }
    void main() {
      float facing = clamp(abs(dot(normalize(outward), normalize(eye))), 0., 1.);
      float rim = pow(1. - facing, 2.4);
      float lines = max(net(nets.x, nets.z), net(nets.y, nets.w)) * inks.z;
      float edge = max(border(nets.x) * inks.x, border(nets.y) * inks.y);
      vec3 light = dark + neon * (inks.w + .75 * rim + lines) + spark * edge;

      // The chest shines with the voice, and what lies round it with it
      float away = distance(at, vec3(0., 6.16, .55));
      light += mix(neon, spark, .5) * life.x * .55 * exp(-away * away * 9.);
      if (kinds > 2.5 && kinds < 3.5) light += mix(spark, bright, life.x) * (.25 + .75 * life.x) * smoothstep(.17, .03, away - .02);

      // Rings of light that run along the arms and legs
      float load = kinds > .5 && kinds < 1.5 ? life.y : kinds > 1.5 && kinds < 2.5 ? life.z : 0.;
      float behind = fract(at.y * .9 + wander.y);
      light += spark * load * (.8 * smoothstep(1., .93, behind) * smoothstep(.72, .97, behind) + .06);

      // The scanning line, with a short tail
      float under = wander.x - at.y;
      light += spark * clamp(life.w * .5 + .5 - abs(under) / slope(at.y), 0., 1.) * .8 + neon * step(0., under) * exp(-under * 7.) * .28;

      float fade = smoothstep(${(LOWEST + .06).toFixed(2)}, ${(LOWEST + .6).toFixed(2)}, at.y);
      gl_FragColor = vec4(min(light, 1.) * fade, fade);
    }`;

  const WHOLE = `
    attribute vec2 corner;
    varying vec2 uv;
    void main() { uv = corner * .5 + .5; gl_Position = vec4(corner, 0., 1.); }`;

  // Four points become one, and what lies in front of something else gets a line round it.
  const OUTLINE = `
    precision highp float;
    varying vec2 uv;
    uniform sampler2D picture, depths;
    uniform vec2 point;
    uniform vec3 spark;
    uniform float wide;
    float far(vec2 a) { return texture2D(depths, a).x; }
    vec4 one(vec2 a) {
      float here = far(a);
      float farthest = max(max(far(a + vec2(point.x * wide, 0.)), far(a - vec2(point.x * wide, 0.))),
                           max(far(a + vec2(0., point.y * wide)), far(a - vec2(0., point.y * wide))));
      vec4 seen = texture2D(picture, a);
      return seen + vec4(spark * .9, 0.) * seen.a * clamp((farthest - here) * 5. / .05 - 1., 0., 1.);
    }
    void main() {
      vec2 h = point * .5;
      gl_FragColor = min((one(uv - h) + one(uv + h) + one(uv + vec2(h.x, -h.y)) + one(uv + vec2(-h.x, h.y))) * .25, 1.);
    }`;

  const BLUR = `
    precision mediump float;
    varying vec2 uv;
    uniform sampler2D picture;
    uniform vec2 point;
    void main() {
      vec4 sum = texture2D(picture, uv) * .204;
      sum += (texture2D(picture, uv + point * 1.407) + texture2D(picture, uv - point * 1.407)) * .304;
      sum += (texture2D(picture, uv + point * 3.294) + texture2D(picture, uv - point * 3.294)) * .094;
      gl_FragColor = sum;
    }`;

  const FINISH = `
    precision highp float;
    varying vec2 uv;
    uniform sampler2D picture, glow;
    void main() {
      vec4 sharp = texture2D(picture, uv);
      vec3 light = sharp.rgb + texture2D(glow, uv).rgb * .85;
      float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) - .5;
      light = clamp(light + grain / 255., 0., 1.);
      gl_FragColor = vec4(light, max(sharp.a * .82, max(light.r, max(light.g, light.b))));
    }`;

  const FINE = 2;          // so many points of the first picture, across and down, become one on the screen

  function chip() {
    const gl = canvas.getContext("webgl", {antialias: false, depth: false, stencil: false, failIfMajorPerformanceCaveat: true});
    if (!gl || !gl.getExtension("OES_standard_derivatives") || !gl.getExtension("WEBGL_depth_texture")) return null;

    function program(points, light, names) {
      const made = gl.createProgram();
      names.forEach((name, n) => gl.bindAttribLocation(made, n, name));
      for (const [kind, source] of [[gl.VERTEX_SHADER, points], [gl.FRAGMENT_SHADER, light]]) {
        const shader = gl.createShader(kind);
        gl.shaderSource(shader, source.trim());
        gl.compileShader(shader);
        gl.attachShader(made, shader);
      }
      gl.linkProgram(made);
      if (!gl.getProgramParameter(made, gl.LINK_STATUS)) {
        const told = gl.getAttachedShaders(made).map(shader => gl.getShaderInfoLog(shader));
        throw new Error([...told, gl.getProgramInfoLog(made)].join(" "));
      }
      const at = {made};
      for (let n = gl.getProgramParameter(made, gl.ACTIVE_UNIFORMS) - 1; n >= 0; n--) {
        const {name} = gl.getActiveUniform(made, n);
        at[name] = gl.getUniformLocation(made, name);
      }
      return at;
    }

    function buffer(target, data) {
      const made = gl.createBuffer();
      gl.bindBuffer(target, made);
      gl.bufferData(target, data, gl.STATIC_DRAW);
      return made;
    }

    function texture(kind, type, filter) {
      const made = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, made);
      for (const [name, value] of [["MIN_FILTER", filter], ["MAG_FILTER", filter], ["WRAP_S", gl.CLAMP_TO_EDGE], ["WRAP_T", gl.CLAMP_TO_EDGE]]) {
        gl.texParameteri(gl.TEXTURE_2D, gl[`TEXTURE_${name}`], value);
      }
      return {made, size(width, height) {
        gl.bindTexture(gl.TEXTURE_2D, made);
        gl.texImage2D(gl.TEXTURE_2D, 0, kind, width, height, 0, kind, type, null);
        Object.assign(this, {width, height});
      }};
    }

    function target(...places) {
      const made = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, made);
      places.forEach((one, n) => {
        const place = n ? gl.DEPTH_ATTACHMENT : gl.COLOR_ATTACHMENT0;
        gl.framebufferTexture2D(gl.FRAMEBUFFER, place, gl.TEXTURE_2D, one.made, 0);
      });
      return made;
    }

    const body = program(BODY_CORNERS, BODY_LIGHT, LAYOUT.map(([name]) => name));
    const [outline, blur, finish] = [OUTLINE, BLUR, FINISH].map(light => program(WHOLE, light, ["corner"]));
    buffer(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(triangles));
    const whole = buffer(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]));
    const figure = buffer(gl.ARRAY_BUFFER, new Float32Array(corners));
    const textures = [
      texture(gl.RGBA, gl.UNSIGNED_BYTE, gl.NEAREST), texture(gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, gl.NEAREST),
      ...[1, 2, 3].map(() => texture(gl.RGBA, gl.UNSIGNED_BYTE, gl.LINEAR)),
    ];
    const [picture, depths, sharp, half, glow] = textures;

    function size(width, height) {
      picture.size(width * FINE, height * FINE);
      depths.size(width * FINE, height * FINE);
      sharp.size(width, height);
      for (const one of [half, glow]) one.size(Math.ceil(width / 2), Math.ceil(height / 2));
    }

    size(1, 1);
    const targets = new Map([[picture, target(picture, depths)], ...[sharp, half, glow].map(one => [one, target(one)])]);
    targets.set(canvas, null);
    gl.disable(gl.BLEND);
    gl.clearColor(0, 0, 0, 0);

    function begin(where, how) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, targets.get(where));
      gl.viewport(0, 0, where.width, where.height);
      gl.useProgram(how.made);
    }

    function filter(from, to, how, point) {
      begin(to, how);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, from.made);
      gl.uniform1i(how.picture, 0);
      if (point) gl.uniform2f(how.point, point[0] / from.width, point[1] / from.height);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }

    function draw(turn, {heart, arms, legs}, wander) {
      const {s, c, t, d, scale} = camera(turn, picture.width, picture.height);
      const {neon, spark, bright, dark} = colours;
      begin(picture, body);
      gl.enable(gl.DEPTH_TEST);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.bindBuffer(gl.ARRAY_BUFFER, figure);
      let offset = 0;
      LAYOUT.forEach(([, many], n) => {
        gl.enableVertexAttribArray(n);
        gl.vertexAttribPointer(n, many, gl.FLOAT, false, SIZE * 4, offset);
        offset += many * 4;
      });
      gl.uniform4f(body.turned, s, c, t, d);
      gl.uniform2f(body.lens, 2 * scale * DISTANCE / picture.width, 2 * scale * DISTANCE / picture.height);
      gl.uniform3fv(body.neon, neon);
      gl.uniform3fv(body.spark, spark);
      gl.uniform3fv(body.bright, bright);
      gl.uniform3fv(body.dark, dark);
      gl.uniform4f(body.life, heart, arms, legs, FINE);
      gl.uniform2f(body.wander, ...wander);
      gl.drawElements(gl.TRIANGLES, triangles.length, gl.UNSIGNED_SHORT, 0);

      gl.disable(gl.DEPTH_TEST);
      gl.bindBuffer(gl.ARRAY_BUFFER, whole);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      for (let n = 1; n < LAYOUT.length; n++) gl.disableVertexAttribArray(n);
      gl.useProgram(outline.made);
      gl.uniform3fv(outline.spark, spark);
      gl.uniform1i(outline.depths, 1);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, depths.made);
      filter(picture, sharp, outline, [1, 1]);
      filter(sharp, half, blur, [1, 0]);
      filter(half, glow, blur, [0, 1]);
      gl.useProgram(finish.made);
      gl.uniform1i(finish.glow, 1);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, glow.made);
      filter(sharp, canvas, finish);
    }

    return {size, draw};
  }

  // ---- What the page calls

  let drawn = null;
  let isStill = false;
  let [lastTurn, wandered] = [0, 0];

  function begin() {
    try {
      drawn = chip();
    } catch (problem) {
      console.warn(`The figure stands still: ${problem.message}`);
      drawn = null;
    }
    isStill = !drawn;
  }

  function resize() {
    const [width, height] = [canvas.clientWidth, canvas.clientHeight].map(side => Math.round(side * devicePixelRatio));
    if (!width || !height || (canvas.width === width && canvas.height === height)) return;
    [canvas.width, canvas.height] = [width, height];
    drawn?.size(width, height);
  }

  function paint(turn, {heart = 0, arms = 0, legs = 0} = {}) {
    if (!drawn) return;
    // The scanning line and the rings go on as far as the figure has turned.
    const step = turn - lastTurn;
    wandered += Math.min(Math.abs(step - TAU * Math.round(step / TAU)), .2);
    lastTurn = turn;
    const way = wandered / TAU * 3 % 1;
    drawn.draw(turn, {heart, arms, legs}, [mix(LOWEST - .2, HIGHEST + 1.2, way), wandered * 1.6 % 1]);
  }

  begin();
  resize();
  drawn?.size(canvas.width, canvas.height);
  // Windows starts the graphics chip anew after a fault or an update of its driver.
  canvas.addEventListener("webglcontextlost", event => event.preventDefault());
  canvas.addEventListener("webglcontextrestored", () => {
    begin();
    isStill = false;
    drawn?.size(canvas.width, canvas.height);
  });
  return {
    paint(turn, life) {
      if (isStill) drawStill(turn, life?.heart ?? 0);
      else paint(turn, life);
    },
    recolour(given) { colours = {...colours, ...given}; },
    resize,
  };
}
