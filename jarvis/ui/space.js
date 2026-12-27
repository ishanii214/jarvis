// The space behind the window: a faint grid far away, huge rings that turn round the reactor at different depths, orbits
// with small bright bodies, and points of light that drift towards the viewer. The page calls paint, nothing here has a
// clock. The reactor is the middle of everything and its radius the measure: x to the right, y up, z to the viewer.

function makeSpace(canvas) {
  const TAU = 2 * Math.PI;
  const EYE = 6;                    // so far is the viewer away from the reactor
  const GRID = 3;                   // and so far behind the reactor lies the grid
  const WAVES = 5;
  const WAVE_SECONDS = 1.7;
  const STARS = 460;
  const BRIGHTEST = .12;            // nothing that can lie behind text is brighter than this share of white
  const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
  const mix = (a, b, share) => a + (b - a) * share;
  const turned = degrees => degrees * TAU / 360;

  // ---- What turns: planes with a depth, a lean, the direction of the lean and a speed. The first one is the room itself.

  const planes = [{depth: 0, lean: 0, towards: 0, speed: 0, way: 0}];
  const strokes = [];
  const bodies = [];

  function plane(depth, lean, towards, speed) {
    planes.push({depth, lean: turned(lean), towards: turned(towards), speed, way: Math.abs(depth * 2.1 + lean) % TAU});
    return planes.length - 1;
  }

  function stroke(on, angle, radius, angleTo, radiusTo, wide, light, lightTo = light) {
    for (const [end, side] of [[0, -1], [0, 1], [1, 1], [0, -1], [1, 1], [1, -1]]) {
      strokes.push(angle, radius, angleTo, radiusTo, side * (end + 1), on, end ? lightTo : light, wide);
    }
  }

  function arc(on, radius, from, to, wide, light, fading = 0) {
    // In degrees. The ends of an open arc fade away.
    const count = Math.ceil((to - from) / 3);
    const at = n => {
      const share = n / count;
      return light * (fading ? Math.min(1, Math.min(share, 1 - share) / fading) : 1);
    };
    for (let n = 0; n < count; n++) {
      const [a, b] = [n, n + 1].map(k => turned(mix(from, to, k / count)));
      stroke(on, a, radius, b, radius, wide, at(n), at(n + 1));
    }
  }

  function ticks(on, inside, outside, from, to, every, wide, light) {
    for (let angle = from; angle < to - .01; angle += every) {
      stroke(on, turned(angle), inside, turned(angle), outside, wide, light);
    }
  }

  function specks(on, radius, angle, light) {
    // A small field of dots, as on a circuit board
    for (let row = 0; row < 4; row++) {
      for (let column = 0; column < 7; column++) {
        const at = turned(angle) + column * .07 / radius * 1.6;
        const r = radius + row * .09;
        stroke(on, at, r, at + .035 / radius, r, 2, light);
      }
    }
  }

  const near = plane(-.8, 7, 30, .05);
  arc(near, 1.72, 0, 360, 1, .17);
  ticks(near, 1.75, 1.80, 0, 360, 3, 1, .13);
  ticks(near, 1.75, 1.87, 0, 360, 30, 1.4, .2);
  arc(near, 1.94, 12, 86, 3, .15, .1);
  arc(near, 1.94, 190, 250, 3, .15, .1);

  const second = plane(-1.7, 10, 140, -.035);
  arc(second, 2.5, 0, 360, 1, .11);
  arc(second, 2.62, 20, 98, 12, .055, .04);
  arc(second, 2.62, 132, 172, 12, .055, .06);
  arc(second, 2.62, 214, 305, 12, .055, .04);
  ticks(second, 2.72, 2.80, 214, 305, 2.5, 1, .11);

  const third = plane(-2.7, 7, 260, .022);
  arc(third, 3.6, -40, 150, 1.2, .13, .15);
  arc(third, 3.6, 190, 290, 1.2, .13, .15);
  ticks(third, 3.64, 3.74, -30, 140, 2, 1, .09);
  ticks(third, 3.64, 3.84, -30, 140, 20, 1.4, .13);
  specks(third, 3.3, 200, .12);
  specks(third, 3.3, 306, .12);

  const fourth = plane(-4, 6, 20, -.014);
  arc(fourth, 5.0, 0, 360, 1, .08);
  arc(fourth, 5.4, 152, 208, 30, .04, .03);
  arc(fourth, 5.4, 212, 236, 30, .022, .05);
  arc(fourth, 5.4, 330, 392, 30, .035, .03);
  arc(fourth, 5.75, 140, 250, 1, .09, .1);
  specks(fourth, 4.5, 60, .1);
  specks(fourth, 4.5, 165, .1);
  specks(fourth, 4.5, 255, .1);

  const fifth = plane(-5.8, 5, 200, .01);
  arc(fifth, 8.2, 0, 360, 1, .075);
  ticks(fifth, 8.3, 8.5, 0, 360, 3, 1, .06);
  arc(fifth, 9.1, 20, 130, 40, .025, .06);
  arc(fifth, 9.1, 230, 280, 40, .025, .06);

  const sixth = plane(-8, 4, 90, -.007);
  arc(sixth, 12, 0, 360, 1, .06);
  arc(sixth, 13, 70, 180, 3, .055, .1);
  arc(sixth, 13, 260, 330, 3, .055, .1);
  for (const angle of [8, 97, 171, 263, 304]) stroke(sixth, turned(angle), 5, turned(angle), 14, 1, 0, .1);

  const inFront = plane(1.2, 13, 320, .028);
  arc(inFront, 2.75, 200, 262, 16, .028, .2);
  arc(inFront, 2.75, 20, 70, 16, .028, .2);
  arc(inFront, 3.0, 100, 330, 1, .06, .3);

  // Orbits: their line shines behind the body and goes out half a turn later
  for (const [radius, lean, towards, speed, size] of [[1.52, 70, 18, .42, 15], [1.9, 75, 128, -.29, 12], [2.55, 79, 62, .19, 13]]) {
    const on = plane(0, lean, towards, speed);
    const count = 150;
    const at = n => .10 + .55 * Math.exp(-n / count * 6.5);
    for (let n = 0; n < count; n++) {
      const [a, b] = [n, n + 1].map(k => -Math.sign(speed) * k / count * TAU);
      stroke(on, a, radius, b, radius, 1.3, at(n), at(n + 1));
    }
    bodies.push([on, radius, size]);
  }

  // Waves that run outwards while Jarvis speaks: rings of radius 1, which grow
  const firstWave = planes.length;
  for (let n = 0; n < WAVES; n++) {
    const on = plane(0, 0, 0, 0);
    arc(on, 1, 0, 360, 1.6, .5);
    arc(on, .97, 0, 360, 14, .10);
  }

  // The points of light: where, where on their way they begin, how large
  const stars = new Float32Array(STARS * 4);
  let last = 7;
  const chance = () => (last = last * 16807 % 2147483647) / 2147483647;
  for (let n = 0; n < STARS; n++) {
    const [angle, away] = [chance() * TAU, Math.sqrt(chance()) * 13 + .4];
    stars.set([Math.cos(angle) * away * 1.3, Math.sin(angle) * away, chance(), 1.1 + 1.5 * chance() ** 3], n * 4);
  }

  // ---- The programs of the graphics chip

  const SEEN = `
    uniform vec4 reactor;     // its middle and radius in points, and how bright its light is
    uniform vec2 screen;
    vec2 seen(vec3 a) { return reactor.xy + reactor.z * a.xy * ${EYE.toFixed(1)} / (${EYE.toFixed(1)} - a.z); }
    vec4 on(vec2 a) { return vec4(a / screen * 2. - 1., 0., 1.); }`;

  const BACK_POINTS = `
    attribute vec2 corner;
    void main() { gl_Position = vec4(corner, 0., 1.); }`;

  const BACK_LIGHT = `
    precision highp float;
    uniform vec4 reactor;
    uniform vec3 neon, spark, dark;
    uniform vec3 right, up;   // the directions of the room
    uniform vec2 drift;
    float chance(vec2 a) { return fract(52.9829189 * fract(dot(a, vec2(.06711056, .00583715)))); }
    float net(vec2 a, float cell, float size) {
      vec2 away = abs(fract(a / cell + .5) - .5) * cell * size;     // in points
      vec2 line = clamp(1. - away, 0., 1.);
      return max(line.x, line.y);
    }
    void main() {
      vec2 at = (gl_FragCoord.xy - reactor.xy) / reactor.z;
      float away = length(at);

      // Where the look meets the grid
      vec3 front = cross(right, up);
      vec3 eye = vec3(0., 0., ${EYE.toFixed(1)});
      vec3 way = vec3(at, -${EYE.toFixed(1)});
      vec3 hit = eye - way * (${GRID.toFixed(1)} + dot(eye, front)) / dot(way, front);
      vec2 place = vec2(dot(hit, right), dot(hit, up));
      float size = reactor.z * ${EYE.toFixed(1)} / (${EYE.toFixed(1)} + ${GRID.toFixed(1)});
      float lines = .035 * net(place, .1, size) + .05 * net(place, .8, size);
      float cloud = .55 + .45 * sin(place.x * .55 + drift.x) * sin(place.y * .7 - drift.y + place.x * .2);

      float glow = .20 * exp(-away * away * .55) * (1. + 1.5 * reactor.w) + .075 * exp(-away * away * .085) + .018 * cloud;
      vec3 light = dark + neon * (glow + lines * cloud * exp(-away * away * .045));
      light += spark * .06 * exp(-away * away * 1.1) * (1. + 2. * reactor.w);
      gl_FragColor = vec4(light + (chance(gl_FragCoord.xy) + chance(gl_FragCoord.yx + 47.) - 1.) / 255., 1.);
    }`;

  const STROKE_POINTS = `
    attribute vec4 ends, how;     // angle and radius of both ends; end and side, plane, light, width
    uniform vec4 planes[${planes.length * 3}];
    varying vec3 cut;             // how far from its middle, half its width, how bright
    ${SEEN}
    vec3 place(int on, vec2 a) {
      return planes[on].xyz + a.y * (cos(a.x) * planes[on + 1].xyz + sin(a.x) * planes[on + 2].xyz);
    }
    void main() {
      int on_ = int(how.y + .5) * 3;
      vec3 a = place(on_, ends.xy), b = place(on_, ends.zw);
      vec2 from = seen(a), to = seen(b);
      vec2 along = normalize(to - from + vec2(1e-5, 0.));
      bool isEnd = abs(how.x) > 1.5;
      float side = sign(how.x) * (how.w * .5 + 1.5);
      vec2 here = (isEnd ? to : from) + vec2(-along.y, along.x) * side;
      float depth = isEnd ? b.z : a.z;
      float inside = distance(here, reactor.xy) / reactor.z;
      cut = vec3(side, how.w * .5, how.z * planes[on_].w * clamp(1. + depth * .28, .5, 1.4) * smoothstep(.75, 1.05, inside));
      gl_Position = on(here);
    }`;

  const STROKE_LIGHT = `
    precision mediump float;
    varying vec3 cut;
    uniform vec3 neon, spark;
    void main() {
      float soft = min(cut.y, 1.) + cut.y * .12;
      float light = cut.z * smoothstep(cut.y + soft * .5 + .5, cut.y - soft * .5 - .5, abs(cut.x));
      gl_FragColor = vec4(mix(neon, spark, clamp(light * 2. - .2, 0., 1.)) * light, 0.);
    }`;

  const POINT_POINTS = `
    attribute vec4 star;          // for a body: its plane, its radius, nothing, its size
    uniform vec4 planes[${planes.length * 3}];
    uniform vec2 drift;           // how far they have come; above 1 for bodies
    varying float light;
    ${SEEN}
    void main() {
      vec3 here;
      float far = ${EYE.toFixed(1)};
      if (drift.y > .5) {
        int on_ = int(star.x + .5) * 3;
        here = planes[on_].xyz + star.y * planes[on_ + 1].xyz;
        light = clamp(1. + here.z * .3, .35, 1.4);
        gl_PointSize = star.w * clamp(1. + here.z * .16, .6, 1.4) * 2.;
        light *= smoothstep(.8, 1.05, distance(seen(here), reactor.xy) / reactor.z);
      } else {
        float way = fract(star.z + drift.x);
        vec3 front = cross(planes[1].xyz, planes[2].xyz);
        here = star.x * planes[1].xyz + star.y * planes[2].xyz + mix(-13., 4., way) * front;
        light = smoothstep(0., .3, way) * smoothstep(1., .85, way) * .5;
        gl_PointSize = star.w * clamp(${EYE.toFixed(1)} / (${EYE.toFixed(1)} - here.z), .6, 2.2) * 2.;
      }
      gl_Position = on(seen(here));
    }`;

  const POINT_LIGHT = `
    precision highp float;
    varying float light;
    uniform vec3 neon, spark;
    uniform vec2 drift;
    void main() {
      float away = length(gl_PointCoord - .5) * 2.;
      float core = drift.y > .5 ? exp(-away * away * 22.) * 1.3 + exp(-away * away * 4.) * .35 : exp(-away * away * 5.);
      core = max(core - .012, 0.) * light;
      gl_FragColor = vec4(mix(neon, spark, .6) * core + vec3(max(core - .8, 0.)), 0.);
    }`;

  // ---- The chip

  let chip = null;
  let colours = {neon: [.12, .61, 1], spark: [.56, .89, 1], dark: [.008, .02, .047]};
  let gain = 1;

  function start() {
    const gl = canvas.getContext("webgl", {alpha: false, antialias: false, depth: false, stencil: false, failIfMajorPerformanceCaveat: true});
    if (!gl) return null;
    const program = (points, light, names) => {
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
        const name = gl.getActiveUniform(made, n).name;
        at[name.replace("[0]", "")] = gl.getUniformLocation(made, name);
      }
      return at;
    };
    const buffer = data => {
      const made = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, made);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      return made;
    };
    return {
      gl,
      back: program(BACK_POINTS, BACK_LIGHT, ["corner"]),
      lines: program(STROKE_POINTS, STROKE_LIGHT, ["ends", "how"]),
      points: program(POINT_POINTS, POINT_LIGHT, ["star"]),
      whole: buffer(new Float32Array([-1, -1, 3, -1, -1, 3])),
      strokes: buffer(new Float32Array(strokes)),
      stars: buffer(stars),
      bodies: buffer(new Float32Array(bodies.flatMap(([on, radius, size]) => [on, radius, 0, size]))),
    };
  }

  // ---- What changes from picture to picture

  const numbers = new Float32Array(planes.length * 12);
  const waves = Array.from({length: WAVES}, () => ({age: WAVE_SECONDS, strength: 0}));
  let before = null;
  let [way, hurry, loud, sinceWave, drift] = [0, 0, 0, 0, 0];

  function put(at, x, y, z, w, tilt) {
    // Turns a direction with the whole room, sideways first
    const [side, depth] = [x * tilt.c + z * tilt.s, z * tilt.c - x * tilt.s];
    numbers[at] = side;
    numbers[at + 1] = y * tilt.d - depth * tilt.t;
    numbers[at + 2] = y * tilt.t + depth * tilt.d;
    numbers[at + 3] = w;
  }

  function place(seconds, tiltX, tiltY) {
    // The room sways a little by itself, so that one sees its depth without touching the mouse.
    const [aside, down] = [tiltX * .16 + .045 * Math.sin(way * .21), tiltY * .12 + .035 * Math.sin(way * .17 + 1)];
    const tilt = {s: Math.sin(aside), c: Math.cos(aside), t: Math.sin(down), d: Math.cos(down)};
    planes.forEach(({depth, lean, towards, way: turn}, n) => {
      const wave = waves[n - firstWave];
      let [size, light] = [1, gain];
      if (wave) {
        const share = wave.age / WAVE_SECONDS;
        size = 1 + 2.6 * (1 - (1 - share) ** 1.8);
        light = gain * wave.strength * (1 - share) ** 2.2;
      }
      const direction = towards + (lean && depth ? way * .02 : 0);
      const [cl, sl, cd, sd] = [Math.cos(lean), Math.sin(lean), Math.cos(direction), Math.sin(direction)];
      const at = n * 12;
      put(at, 0, 0, depth, light, tilt);
      [turn - direction, turn - direction + TAU / 4].forEach((angle, k) => {
        const [along, across] = [Math.cos(angle) * size, Math.sin(angle) * size];
        put(at + 4 + 4 * k, along * cd - across * cl * sd, along * sd + across * cl * cd, across * sl, 0, tilt);
      });
    });
  }

  function paint(seconds, {x, y, radius, tiltX = 0, tiltY = 0, level = 0, busy = 0}) {
    const step = before === null ? 0 : clamp(seconds - before, 0, .1);
    before = seconds;
    hurry += (busy - hurry) * (1 - Math.exp(-step * 3));
    loud += (level - loud) * (1 - Math.exp(-step * (level > loud ? 18 : 5)));
    const passed = step * (1 + 6 * hurry);
    way += passed;
    drift = (drift + passed / 75) % 1;
    for (const one of planes) one.way = (one.way + one.speed * passed) % TAU;
    for (const wave of waves) wave.age = Math.min(wave.age + step, WAVE_SECONDS);
    sinceWave += step;
    if (level > .12 && sinceWave > .55 - .27 * level) {
      const oldest = waves.reduce((a, b) => b.age > a.age ? b : a);
      Object.assign(oldest, {age: 0, strength: .35 + .65 * level});
      sinceWave = 0;
    }
    if (!chip || chip.gl.isContextLost()) return;
    place(seconds, tiltX, tiltY);

    const {gl, back, lines, points} = chip;
    const {neon, spark, dark} = colours;
    const [width, height] = [canvas.width, canvas.height];
    const scale = width / (canvas.clientWidth || width);
    const reactor = [x * scale, height - y * scale, radius * scale, loud];
    gl.viewport(0, 0, width, height);
    gl.disable(gl.BLEND);
    gl.useProgram(back.made);
    gl.bindBuffer(gl.ARRAY_BUFFER, chip.whole);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.uniform4f(back.reactor, ...reactor);
    gl.uniform3fv(back.neon, neon.map(value => value * gain));
    gl.uniform3fv(back.spark, spark.map(value => value * gain));
    gl.uniform3fv(back.dark, dark);
    gl.uniform3f(back.right, numbers[4], numbers[5], numbers[6]);
    gl.uniform3f(back.up, numbers[8], numbers[9], numbers[10]);
    gl.uniform2f(back.drift, way * .05, way * .037);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    for (const one of [lines, points]) {
      gl.useProgram(one.made);
      gl.uniform4f(one.reactor, ...reactor);
      gl.uniform2f(one.screen, width, height);
      gl.uniform3fv(one.neon, neon);
      gl.uniform3fv(one.spark, spark);
      gl.uniform4fv(one.planes, numbers);
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, chip.stars);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
    gl.uniform2f(points.drift, drift, 0);
    gl.drawArrays(gl.POINTS, 0, STARS);
    gl.bindBuffer(gl.ARRAY_BUFFER, chip.bodies);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);
    gl.uniform2f(points.drift, 0, 1);
    gl.drawArrays(gl.POINTS, 0, bodies.length);

    gl.useProgram(lines.made);
    gl.bindBuffer(gl.ARRAY_BUFFER, chip.strokes);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.drawArrays(gl.TRIANGLES, 0, strokes.length / 8);
    gl.disableVertexAttribArray(1);
  }

  function recolour(given) {
    colours = {...colours, ...given};
    // Green and orange are brighter to the eye than blue. All of them are kept equally faint.
    const [r, g, b] = colours.neon;
    gain = Math.min(1, .53 / (.2126 * r + .7152 * g + .0722 * b));
  }

  function resize() {
    const [width, height] = [canvas.clientWidth, canvas.clientHeight];
    if (!width || !height || (canvas.width === width && canvas.height === height)) return;
    [canvas.width, canvas.height] = [width, height];
  }

  try {
    chip = start();
  } catch (problem) {
    console.warn(`No space behind the window: ${problem.message}`);
  }
  if (!chip) return null;
  canvas.addEventListener("webglcontextlost", event => event.preventDefault());
  canvas.addEventListener("webglcontextrestored", () => { chip = start(); });
  recolour({});
  resize();
  return {paint, recolour, resize};
}
