/* Décor animé : ciel de nuit en shader WebGL (étoiles, lune, ville, lampadaires)
   et neige qui tombe, éclairée quand elle passe près des lampadaires. */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var skyCanvas = document.getElementById("sky");
  var snowCanvas = document.getElementById("snow");
  if (!skyCanvas || !snowCanvas) return;

  var MAX_LAMPS = 4;
  var LAMP_HEIGHT = 0.27;     // hauteur d'un lampadaire, en fraction de l'écran
  var MOON = [0.82, 0.8];     // position de la lune (x, y depuis le bas)

  var width = 0, height = 0, lamps = [];

  // Même formule que dans le shader : hauteur de la neige au sol.
  function groundAt(x, aspect) {
    var px = x * aspect;
    return 0.13 + 0.015 * Math.sin(px * 5.0) + 0.008 * Math.sin(px * 13.0 + 1.0);
  }

  // Lampadaires sur les côtés, pour ne pas être cachés par le contenu.
  function placeLamps() {
    var xs = width >= 1100 ? [0.05, 0.17, 0.83, 0.95] : [0.07, 0.93];
    var aspect = width / height;
    lamps = xs.map(function (x) { return [x, groundAt(x, aspect) + LAMP_HEIGHT]; });
  }

  /* --- Shader du ciel ---------------------------------------------------- */

  var VERTEX = "attribute vec2 a_pos; void main() { gl_Position = vec4(a_pos, 0.0, 1.0); }";

  var FRAGMENT = [
    "precision mediump float;",
    "uniform vec2 u_res;",
    "uniform float u_time;",
    "uniform vec2 u_lamps[" + MAX_LAMPS + "];",
    "uniform int u_count;",
    "uniform vec2 u_moon;",

    "float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }",

    "float ground(float px) { return 0.13 + 0.015 * sin(px * 5.0) + 0.008 * sin(px * 13.0 + 1.0); }",

    "void main() {",
    "  vec2 uv = gl_FragCoord.xy / u_res;",
    "  float aspect = u_res.x / u_res.y;",
    "  vec2 p = vec2(uv.x * aspect, uv.y);",
    "  vec3 warm = vec3(1.0, 0.66, 0.30);",

    // Ciel : dégradé bleu nuit
    "  vec3 col = mix(vec3(0.08, 0.15, 0.32), vec3(0.01, 0.025, 0.075), smoothstep(0.0, 0.95, uv.y));",

    // Étoiles qui scintillent
    "  vec2 sp = p * 70.0;",
    "  vec2 id = floor(sp);",
    "  float h = hash(id);",
    "  if (h > 0.975) {",
    "    vec2 c = vec2(hash(id + 1.3), hash(id + 7.1)) * 0.6 + 0.2;",
    "    float d = length(fract(sp) - c);",
    "    float tw = 0.55 + 0.45 * sin(u_time * (1.2 + h * 3.0) + h * 60.0);",
    "    col += vec3(1.0, 0.95, 0.85) * smoothstep(0.14, 0.0, d) * tw * smoothstep(0.3, 0.65, uv.y);",
    "  }",

    // Lune et son halo
    "  vec2 m = vec2(u_moon.x * aspect, u_moon.y);",
    "  float md = length(p - m);",
    "  float r = 0.075;",
    "  col += vec3(0.95, 0.9, 0.75) * 0.22 / (1.0 + pow(md / r, 2.0) * 2.5);",
    "  float crater = 0.93 + 0.07 * sin((p.x - m.x) * 90.0) * sin((p.y - m.y) * 70.0);",
    "  col = mix(col, vec3(1.0, 0.96, 0.84) * crater, smoothstep(r, r - 0.003, md));",

    // Ville au loin : maisons, toits et fenêtres allumées
    "  float bx = p.x * 11.0;",
    "  float bid = floor(bx);",
    "  float fx = fract(bx);",
    "  float bh = 0.16 + hash(vec2(bid, 3.0)) * 0.09;",
    "  float roof = bh + (0.5 - abs(fx - 0.5)) * 0.07 * step(0.45, hash(vec2(bid, 9.0)));",
    "  float g = ground(p.x);",
    "  if (uv.y < roof && uv.y > g - 0.02) {",
    "    col = vec3(0.025, 0.04, 0.09);",
    "    vec2 wp = vec2(fx * 4.0, uv.y * 55.0);",
    "    vec2 wid = floor(wp);",
    "    vec2 wf = fract(wp);",
    "    float lit = step(0.7, hash(wid + bid * 7.0));",
    "    float inside = step(0.3, wf.x) * step(wf.x, 0.7) * step(0.3, wf.y) * step(wf.y, 0.75);",
    "    float below = step(uv.y, bh - 0.02) * step(g + 0.01, uv.y) * step(0.2, fx) * step(fx, 3.8);",
    "    col = mix(col, warm * (0.75 + 0.25 * sin(u_time * 0.5 + bid)), lit * inside * below);",
    "  }",

    // Neige au sol
    "  if (uv.y < g) {",
    "    col = mix(vec3(0.15, 0.21, 0.35), vec3(0.32, 0.4, 0.58), smoothstep(g - 0.13, g, uv.y));",
    "  }",

    // Lampadaires : poteau, lanterne, halo, cône de lumière et flaque sur la neige
    "  for (int i = 0; i < " + MAX_LAMPS + "; i++) {",
    "    if (i >= u_count) break;",
    "    vec2 lp = vec2(u_lamps[i].x * aspect, u_lamps[i].y);",
    "    vec2 d = p - lp;",
    "    float dist = length(d);",
    "    float fi = float(i);",
    "    float flick = 0.92 + 0.08 * sin(u_time * 11.0 + fi * 1.7) * sin(u_time * 4.3 + fi);",
    "    float lg = ground(lp.x);",

    "    if (d.y < 0.0) {",
    "      float depth = -d.y;",
    "      float spread = depth * 0.55 + 0.012;",
    "      float cone = smoothstep(spread, spread * 0.2, abs(d.x)) * exp(-depth * 3.0);",
    "      col += warm * cone * 0.2 * flick;",
    "    }",

    "    if (uv.y < g + 0.005) {",
    "      float e = length(vec2(d.x, (uv.y - lg) * 3.0));",
    "      col += warm * 0.45 * exp(-e * e * 55.0) * flick;",
    "    }",

    // Le lampadaire lui-même, dessiné par-dessus sa propre lumière
    "    if (abs(d.x) < 0.0045 && uv.y < lp.y - 0.012 && uv.y > lg - 0.015) col = vec3(0.03, 0.03, 0.05);",
    "    if (abs(d.x) < 0.012 && uv.y > lg - 0.015 && uv.y < lg + 0.01) col = vec3(0.03, 0.03, 0.05);",
    "    if (abs(d.x) < 0.016 + d.y * 0.4 && d.y > -0.014 && d.y < 0.02) col = vec3(0.04, 0.04, 0.06);",
    "    if (abs(d.x) < 0.011 && d.y > -0.011 && d.y < 0.01) col = mix(warm, vec3(1.0, 0.95, 0.8), 0.5) * 1.3 * flick;",

    "    col += warm * 0.0011 / (dist * dist + 0.0016) * flick;",
    "  }",

    // Vignette douce
    "  col *= 1.0 - 0.3 * pow(length(uv - 0.5) * 1.15, 2.0);",
    "  gl_FragColor = vec4(col, 1.0);",
    "}"
  ].join("\n");

  var gl = null, program = null, uniforms = {};

  function compile(type, source) {
    var shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.warn(gl.getShaderInfoLog(shader));
      return null;
    }
    return shader;
  }

  function initSky() {
    gl = skyCanvas.getContext("webgl", { antialias: false, alpha: false });
    if (!gl) return false;

    var vs = compile(gl.VERTEX_SHADER, VERTEX);
    var fs = compile(gl.FRAGMENT_SHADER, FRAGMENT);
    if (!vs || !fs) return false;

    program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return false;
    gl.useProgram(program);

    var buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    var pos = gl.getAttribLocation(program, "a_pos");
    gl.enableVertexAttribArray(pos);
    gl.vertexAttribPointer(pos, 2, gl.FLOAT, false, 0, 0);

    ["u_res", "u_time", "u_lamps", "u_count", "u_moon"].forEach(function (name) {
      uniforms[name] = gl.getUniformLocation(program, name);
    });
    return true;
  }

  function resizeSky() {
    if (!gl) return;
    // Rendu en résolution réduite : les halos sont doux, et ça ménage les téléphones.
    var scale = Math.min(window.devicePixelRatio || 1, 1.5) * 0.6;
    skyCanvas.width = Math.max(1, Math.round(width * scale));
    skyCanvas.height = Math.max(1, Math.round(height * scale));
    gl.viewport(0, 0, skyCanvas.width, skyCanvas.height);

    var flat = new Float32Array(MAX_LAMPS * 2);
    lamps.forEach(function (l, i) { flat[i * 2] = l[0]; flat[i * 2 + 1] = l[1]; });
    gl.uniform2fv(uniforms.u_lamps, flat);
    gl.uniform1i(uniforms.u_count, lamps.length);
    gl.uniform2f(uniforms.u_moon, MOON[0], MOON[1]);
    gl.uniform2f(uniforms.u_res, skyCanvas.width, skyCanvas.height);
  }

  function drawSky(time) {
    if (!gl) return;
    gl.uniform1f(uniforms.u_time, time / 1000);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  /* --- Neige ------------------------------------------------------------- */

  var ctx = snowCanvas.getContext("2d");
  var flakes = [];

  function makeFlake(randomY) {
    var r = 0.6 + Math.random() * 2.3;
    return {
      x: Math.random() * width,
      y: randomY ? Math.random() * height : -5,
      r: r,
      vy: 0.25 + r * 0.32,
      phase: Math.random() * Math.PI * 2,
      sway: 0.3 + Math.random() * 0.7,
      alpha: 0.45 + Math.random() * 0.5
    };
  }

  function resizeSnow() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    snowCanvas.width = Math.round(width * dpr);
    snowCanvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var count = Math.min(220, Math.round((width * height) / 8000));
    flakes = [];
    for (var i = 0; i < count; i++) flakes.push(makeFlake(true));
  }

  function drawSnow(time, step) {
    ctx.clearRect(0, 0, width, height);
    var heads = lamps.map(function (l) { return [l[0] * width, (1 - l[1]) * height]; });
    var reach = Math.max(120, height * 0.28);

    for (var i = 0; i < flakes.length; i++) {
      var f = flakes[i];
      if (step) {
        f.y += f.vy * step;
        f.x += Math.sin(time / 1400 + f.phase) * f.sway * 0.5 * step;
        if (f.y > height + 5) flakes[i] = f = makeFlake(false);
        if (f.x < -5) f.x = width + 5;
        if (f.x > width + 5) f.x = -5;
      }

      // Plus le flocon est proche d'un lampadaire, plus il brille en orangé.
      var light = 0;
      for (var j = 0; j < heads.length; j++) {
        var dx = f.x - heads[j][0];
        var dy = f.y - heads[j][1];
        light = Math.max(light, Math.exp(-(dx * dx + dy * dy) / (reach * reach)));
      }
      var g = Math.round(255 - 70 * light);
      var b = Math.round(255 - 150 * light);
      ctx.fillStyle = "rgba(255," + g + "," + b + "," + Math.min(1, f.alpha + light * 0.5) + ")";
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r * (1 + light * 0.35), 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /* --- Boucle ------------------------------------------------------------ */

  function resize() {
    width = window.innerWidth;
    height = window.innerHeight;
    placeLamps();
    resizeSky();
    resizeSnow();
    if (reduceMotion) {
      drawSky(0);
      drawSnow(0, 0);
    }
  }

  if (!initSky()) {
    gl = null;
    skyCanvas.style.display = "none";
  }

  var resizeTimer;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(resize, 150);
  });
  resize();

  if (reduceMotion) return;

  var last = performance.now();
  var lastSky = 0;
  function frame(now) {
    var step = Math.min((now - last) / 16.7, 3);
    last = now;
    if (now - lastSky > 33) {   // le ciel bouge lentement : 30 images/s suffisent
      drawSky(now);
      lastSky = now;
    }
    drawSnow(now, step);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
