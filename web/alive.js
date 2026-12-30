// Ko〜AI Living Portrait Engine — animates any portrait from image + depth map.
// Raw WebGL, no deps. Fallback: caller keeps the plain <img> when depth is absent.
// Motion: breathing scale, idle parallax drift, hair/fabric sway (depth-masked).
// Blink-cut & defocus-dissolve transitions land with the wardrobe build.
"use strict";
function alivePortrait(canvas, imgSrc, depthSrc, opts) {
  opts = opts || {};
  const gl = canvas.getContext("webgl", { alpha: false, antialias: false,
    preserveDrawingBuffer: false, powerPreference: "low-power" })
    || canvas.getContext("experimental-webgl");
  if (!gl) { window.__aliveFail = "nocontext"; return null; }

  const VS = `
    attribute vec2 aPos;
    varying vec2 vUv;
    void main(){ vUv = aPos * 0.5 + 0.5;
      gl_Position = vec4(aPos.x, -aPos.y, 0.0, 1.0); }`;   // flip Y: image space top-down

  const FS = `
    precision mediump float;
    varying vec2 vUv;
    uniform sampler2D uImg;
    uniform sampler2D uDepth;
    uniform float uT;          // seconds
    uniform vec2 uPar;         // parallax offset (-1..1)
    uniform float uAlive;      // 0..1 master switch (fade motion on tab focus etc.)
    vec2 disp(vec2 uv, float d, float t){
      float face = smoothstep(0.30, 0.62, uv.y);            // below hairline: less sway
      float hair = 1.0 - face;
      float edge = smoothstep(0.12, 0.55, abs(d - 0.5));    // depth edges move more
      float sway = (sin(t * 1.1 + uv.y * 7.0) * 0.6 + sin(t * 0.37 + uv.x * 5.0) * 0.4);
      float amp  = (0.0020 * hair * edge + 0.0006) * uAlive;
      float breath = 1.0 + 0.012 * sin(t * 1.6) * uAlive;   // slow chest breath
      vec2 c = uv - 0.5;
      uv = 0.5 + c / breath;                                 // subtle whole-frame swell
      uv.x += sway * amp;
      uv += uPar * (0.016 * (d - 0.5) + 0.004) * uAlive;     // depth-layered parallax
      return uv;
    }
    void main(){
      float d = texture2D(uDepth, vUv).r;
      vec2 uv = disp(vUv, d, uT);
      gl_FragColor = vec4(texture2D(uImg, uv).rgb, 1.0);
    }`;

  function shader(type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) { console.warn("alive shader:", gl.getShaderInfoLog(s)); return null; }
    return s;
  }
  const vs = shader(gl.VERTEX_SHADER, VS), fs = shader(gl.FRAGMENT_SHADER, FS);
  if (!vs || !fs) { window.__aliveFail = "shader:" + gl.getShaderInfoLog(vs || fs); return null; }
  const prog = gl.createProgram();
  gl.attachShader(prog, vs); gl.attachShader(prog, fs); gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { window.__aliveFail = "link:" + gl.getProgramInfoLog(prog); return null; }
  gl.useProgram(prog);

  const buf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
  const aPos = gl.getAttribLocation(prog, "aPos");
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

  const U = { t: gl.getUniformLocation(prog, "uT"), par: gl.getUniformLocation(prog, "uPar"),
              alive: gl.getUniformLocation(prog, "uAlive") };
  gl.uniform1i(gl.getUniformLocation(prog, "uImg"), 0);
  gl.uniform1i(gl.getUniformLocation(prog, "uDepth"), 1);

  function tex(unit, src, done, onDead) {
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE,
                  new Uint8Array([0, 0, 0, 255]));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    const im = new Image();
    im.onload = () => {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im);
      done();
    };
    im.onerror = (e) => {
      (window.__aliveImgFail = window.__aliveImgFail || []).push(src + ":" + e.type);
      if (onDead) onDead();                       // caller decides: keep drawing or bail out
      else done();                                // aux layer: proceed without it, never stall
    };
    im.src = src;
    return im;
  }

  let ready = 0, raf = 0, alive = 1, par = [0, 0], t0 = performance.now();
  function frame() {
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1, 3);  // static quad — dpr3 costs the GPU nothing
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr; canvas.height = h * dpr;
      gl.viewport(0, 0, canvas.width, canvas.height);
    }
    canvas.dataset.rd = String(ready);
    if (ready >= 2) {
      const t = (performance.now() - t0) / 1000;
      // idle parallax drift: two slow sines, human-ish wandering gaze of the camera
      const px = Math.sin(t * 0.23) * 0.6 + Math.sin(t * 0.11) * 0.4;
      const py = Math.cos(t * 0.17) * 0.5 + Math.sin(t * 0.07) * 0.3;
      gl.uniform1f(U.t, t);
      gl.uniform2f(U.par, px, py);
      gl.uniform1f(U.alive, alive);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    raf = requestAnimationFrame(frame);
  }
  tex(0, imgSrc, () => ready++, () => { window.__beacon && window.__beacon("face-tex-fail:" + imgSrc); stop(); canvas.remove(); });
  tex(1, depthSrc, () => ready++);
  // debug/test hooks (used by headless checks; harmless in prod)
  canvas.__gl = gl;
  canvas.__render = () => {
    const w = canvas.clientWidth || 300, h = canvas.clientHeight || 300;
    const dpr = Math.min(devicePixelRatio || 1, 3);
    if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = h * dpr;
      gl.viewport(0, 0, canvas.width, canvas.height); }
    const t = (performance.now() - t0) / 1000;
    gl.uniform1f(U.t, t); gl.uniform2f(U.par, 0, 0); gl.uniform1f(U.alive, 1);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    return ready;
  };

  // pause motion when tab hidden (battery; owner's tablet lives on the charger)
  document.addEventListener("visibilitychange", () => { alive = document.hidden ? 0 : 1; });

  // iOS kills WebGL contexts under memory pressure (texture reloads are the classic trigger).
  // A dead context paints nothing — the transparent canvas over the retired photo reads as "she vanished".
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    (window.__aliveFail = window.__aliveFail || []).push("contextlost");
    window.__beacon && window.__beacon("gl-context-lost");
    stop(); window.__alive = null; canvas.remove();          // app's watchdog restores the photo
  });

  canvas.classList.add("live-canvas");
  canvas.style.opacity = 0;
  const fade = () => { canvas.style.transition = "opacity 1.2s"; canvas.style.opacity = 1; };
  // fade only once a real frame is on the glass (dataset.rd is written by frame()):
  // throttled/paused rAF devices keep the photo underneath instead of flashing a black circle
  const watch = setInterval(() => { if (+canvas.dataset.rd >= 2) { clearInterval(watch); fade(); } }, 200);

  return {
    stop() { cancelAnimationFrame(raf); clearInterval(watch); },
    setDepth(src) { ready = Math.min(ready, 1); tex(1, src, () => ready++); },
    probe() {                            // true only if a real, visible face is on the glass
      if (ready < 2 || !canvas.__render()) return false;
      const px = new Uint8Array(4);
      gl.readPixels((canvas.width >> 1) - 1, (canvas.height >> 1) - 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
      return px[3] > 8 && (px[0] + px[1] + px[2]) > 24;   // non-transparent, non-black
    },
    setPair(imgSrc, depthSrc) {          // wardrobe change: swap both textures atomically-ish
      ready = Math.min(ready, 0);
      tex(0, imgSrc, () => ready++, () => { window.__beacon && window.__beacon("face-tex-fail:" + imgSrc); stop(); canvas.remove(); }); tex(1, depthSrc, () => ready++);
    },
  };
}
