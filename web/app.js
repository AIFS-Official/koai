// Ko〜AI v0.2 — 代理欄 + 資訊欄 shell.
// Gestures: agent panel ↕ = swap soul | badge tap = voice | double = eyes | long = pet
// top edge ↓ = chat-history glass | bottom edge ↑ = organ dashboard glass
(async function () {
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const qs = new URLSearchParams(location.search);
  // remember-and-return: open bare URL (PWA icon) and you land on last face (owner ask)
  let lastFace = null;
  try { lastFace = localStorage.getItem("koaiFace"); } catch (e) {}
  if (!qs.get("profile") && lastFace) { location.replace("?profile=" + lastFace); return; }
  const profile = qs.get("profile") || "luna";
  try { localStorage.setItem("koaiFace", profile); } catch (e) {}
  try { const c0 = await (await fetch("/config.json")).json();
        if (c0.lang) { KOAI_LANG = c0.lang; try { localStorage.setItem("koaiLang", c0.lang); } catch (e) {} } } catch (e) {}
  applyI18n();
  pullLog();
  setTimeout(() => pillWake(6000), 1200);   // wake & greet the room, then sleep
  const glyphs = { idle: "◔", thinking: "◑", talking: "●", affection: "♡", asleep: "−", alarm: "!", celebrate: "✧" };
  const moodText = { idle: "", thinking: "thinking", talking: "speaking", affection: "♡", asleep: "asleep", alarm: "heart_bad", celebrate: "✧" };
  let state = "idle", stateUntil = 0, lastEvent = 0, missCount = 0, lastAct = Date.now();
  let firstLoad = true, profiles = [profile], vitals = [];
  document.body.dataset.portrait = matchMedia("(orientation:portrait)").matches;
  matchMedia("(orientation:portrait)").addEventListener("change", e => { document.body.dataset.portrait = e.matches; });

  // profile (display name / palette / voice) — optional, silently default
  let langPref = "zh-TW", voicePref = null, accentHue = 275;
  try {
    const _pr = await (await fetch("/profiles")).json();
    profiles = _pr.profiles || [profile];
    if (_pr.mode === "agent" && profiles.length && !profiles.includes(profile)) {
      const q2 = new URLSearchParams(qs); q2.set("profile", profiles[0]);
      location.replace("?" + q2.toString());   // agent retired this face — step onto a live one
      return;
    }
    if (profiles.includes(profile)) {
      const p = await (await fetch("/profiles/" + profile + ".json")).json();
      document.getElementById("name").textContent = (p.display_name || profile).toUpperCase();
      if (p.accent) {
        document.documentElement.style.setProperty("--accent", p.accent);
        const m = String(p.accent).match(/^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
        if (m) {
          const r = parseInt(m[1], 16) / 255, g = parseInt(m[2], 16) / 255, b = parseInt(m[3], 16) / 255;
          const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
          if (d) accentHue = 60 * ((mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4));
        }
      }
      langPref = p.language || langPref;
      if (p.voice && "speechSynthesis" in window)
        voicePref = (speechSynthesis.getVoices() || []).find(v => v.name.includes(p.voice)) || null;
      // real face over the orb when the profile ships art; orb remains the fallback
      const fi = document.getElementById("faceimg");
      if (fi && p.avatar) applyFace(p.avatar);
    }
  } catch (e) {}

  // --- the orb: her pre-launch face. One living light-ball, state-driven (owner 12-28:
  // 「先把圖像移除，上線前只有一個類似Siri圖標的動畫就好」). Photos return later. ---
  (function orb() {
    const cv = document.getElementById("orbcv"), g = cv.getContext("2d");
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const modes = {
      idle:      { spd: 0.35, amp: 0.16, glow: 0.90 },
      thinking:  { spd: 1.10, amp: 0.22, glow: 1.00 },
      talking:   { spd: 1.90, amp: 0.38, glow: 1.15 },
      affection: { spd: 0.80, amp: 0.30, glow: 1.10, hue: -40 },
      asleep:    { spd: 0.10, amp: 0.05, glow: 0.25 },
      alarm:     { spd: 2.60, amp: 0.45, glow: 1.30, hue: 100 },
      celebrate: { spd: 1.60, amp: 0.40, glow: 1.20, hue: 40  },
    };
    function frame(ts) {
      requestAnimationFrame(frame);
      const dpr = Math.min(devicePixelRatio || 1, 2), s = Math.round(cv.clientWidth * dpr);
      if (s > 16 && cv.width !== s) { cv.width = s; cv.height = s; cv.dataset.rd = (cv.dataset.rd || 0) + 1; }
      if (!cv.width || document.hidden) return;
      const st = document.body.dataset.state || "idle";
      const mo = modes[st] || modes.idle;
      const t = ts / 1000 * (reduced ? 0.3 : 1) * mo.spd;
      const w = cv.width, c = w / 2, hs = mo.hue || 0;
      g.clearRect(0, 0, w, w);
      g.globalCompositeOperation = "lighter";
      for (let k = 0; k < 4; k++) {                    // four orbiting plasma lobes = the blob
        const ph = t + k * Math.PI / 2;
        const x = c + Math.cos(ph) * w * 0.09 * (1 + mo.amp);
        const y = c + Math.sin(ph * 1.13) * w * 0.09 * (1 + mo.amp);
        const h = (accentHue + hs + k * 26 + Math.sin(t * 0.5 + k) * 18 + 720) % 360;
        const rad = w * 0.22 * (1 + mo.amp * Math.sin(ph * 2));
        const gr = g.createRadialGradient(x, y, 0, x, y, rad);
        gr.addColorStop(0, "hsla(" + h + ",95%,66%," + (0.85 * mo.glow) + ")");
        gr.addColorStop(0.6, "hsla(" + h + ",90%,45%," + (0.35 * mo.glow) + ")");
        gr.addColorStop(1, "hsla(0,0%,0%,0)");
        g.fillStyle = gr;
        g.beginPath(); g.arc(x, y, rad, 0, 7); g.fill();
      }
      const core = g.createRadialGradient(c, c, 0, c, c, w * 0.16);   // white-hot heart
      core.addColorStop(0, "hsla(" + ((accentHue + hs) % 360) + ",60%,92%," + (0.5 * mo.glow) + ")");
      core.addColorStop(1, "rgba(0,0,0,0)");
      g.fillStyle = core; g.beginPath(); g.arc(c, c, w * 0.16, 0, 7); g.fill();
    }
    requestAnimationFrame(frame);
  })();

  // ?debug=1 vitals overlay — owner screenshot triage for "her face vanished" cases
  if (new URLSearchParams(location.search).get("debug") === "1") {
    const d = document.createElement("div");
    d.style.cssText = "position:fixed;left:6px;bottom:46px;z-index:99;font:11px monospace;color:#8fE8;" +
      "background:#000a;padding:6px 8px;border-radius:8px;white-space:pre;pointer-events:none";
    document.body.append(d);
    setInterval(() => {
      const cv = document.getElementById("orbcv");
      d.textContent = "orb:" + (cv ? cv.width + "px" : "N") +
        " frames:" + (cv && cv.dataset.rd || 0) +
        " st:" + document.body.dataset.state;
    }, 1000);
  }

  function beacon(m) {
    try {
      fetch("/debug", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({msg: m, ver: (document.getElementById("ver") || {}).textContent,
                              ua: navigator.userAgent.slice(0, 60)})}).catch(() => {});
    } catch (e) {}
  }
  window.__beacon = beacon;
  window.addEventListener("error", e => { try { beacon("JSERR: " + (e.message || "?") + " @" + (e.filename || "").split("/").pop() + ":" + e.lineno); } catch (_) {} });
  window.addEventListener("unhandledrejection", e => { try { beacon("REJ: " + String((e.reason && (e.reason.message || e.reason)) || "?").slice(0, 120)); } catch (_) {} });
  beacon("boot");

  // the settings sheet tells us her face changed — repaint live, the sheet stays open (owner 12-29)
  function applyFace(img, attempt) {                // one painter, boot semantics (owner 12-29); retry ladder: a flaky tunnel must not steal her face
    const fi = document.getElementById("faceimg"), oc = document.getElementById("orbcv");
    if (!fi || !oc) return;
    if (img) {
      const a = attempt || 0;
      fi.onerror = () => {
        if (a < 4) setTimeout(() => applyFace(img, a + 1), 1200 * (a + 1));
        else { fi.hidden = true; oc.style.display = ""; }
      };
      fi.src = a ? img.split("?")[0] + "?r" + a + "=" + Date.now() : img;
      fi.hidden = false; oc.style.display = "none";
    } else { fi.hidden = true; oc.style.display = ""; }
  }
  window.addEventListener("message", e => {
    const d = e.data || {};
    if (d.koai === "name") {              // the brain introduced herself — paint it on the stage
      if (d.profile === profile) document.getElementById("name").textContent = String(d.name || "").toUpperCase();
      return;
    }
    if (d.koai !== "face" || d.profile !== profile) return;
    applyFace(d.img || null);
  });
  // coming back to foreground = safe moment to re-learn her face (heals stale PWA sessions)
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    fetch("/profiles/" + profile + ".json?_=" + Date.now(), { cache: "no-store" })
      .then(r => r.json()).then(g => {
        if (g.error) return;                        // a failed lookup must never strip her face (owner 12-29 orb bug second layer)
        if (!g.avatar) { applyFace(null); return; }
        const fi = document.getElementById("faceimg");
        applyFace(g.avatar, fi && fi.hidden ? 1 : 0);   // only bust the cache when she is actually stuck as an orb
      }).catch(() => {});
  });

  function setState(s, holdMs) {
    state = s; stateUntil = Date.now() + (holdMs || 0);
    if (s !== "idle") lastAct = Date.now();     // any life resets her boredom clock
    document.body.dataset.state = s;
    document.getElementById("glyph").textContent = glyphs[s] || glyphs.idle;
    const _mood = { thinking: "thinking", talking: "speaking", asleep: "asleep", alarm: "heart_bad" }[s];
    document.getElementById("mood").textContent = _mood ? t(_mood) : (moodText[s] || "");
  }

  // --- logs: chat card = session whispers; history glass = durable text log
  // (device mirror in localStorage + bridge rings: survives reload, no audio) ---
  const logs = [];
  const LKEY = "koaiLog-" + profile;
  let memLog = [];
  try { memLog = JSON.parse(localStorage.getItem(LKEY) || "[]"); } catch (e) {}
  const normTx = s => s.replace(/^\u00bb /, "").trim().slice(0, 80);
  function memPush(t, x) {
    memLog.unshift({ t: t, x: x });
    for (let i = memLog.length - 1; i > 0; i--)      // same words within 6 min = one memory
      if (normTx(memLog[i].x) === normTx(x) && Math.abs(memLog[i].t - t) < 360000) memLog.splice(i, 1);
    memLog.splice(300);
    try { localStorage.setItem(LKEY, JSON.stringify(memLog)); } catch (e) {}
    if (document.getElementById("histo").classList.contains("open")) renderHistory();
  }
  async function pullLog() {
    try {
      const r = await (await fetch("/log?profile=" + profile)).json();
      if (r.cut) try { localStorage.setItem("koaiLogCut-" + profile, Math.round(r.cut * 1000)); } catch (e) {}
      for (const e of (r.entries || [])) {
        if (!e.t) continue;
        const x = (e.src === "user" ? "\u00bb " : "") + e.text, tt = Math.round(e.t * 1000);
        if (memLog.some(m => Math.abs(m.t - tt) < 60000 && normTx(m.x) === normTx(x))) continue;
        memLog.push({ t: tt, x: x });
      }
      memLog.sort((a, b) => b.t - a.t);
      memLog.splice(300);
      try { localStorage.setItem(LKEY, JSON.stringify(memLog)); } catch (e) {}
      renderHistory();
    } catch (e) {}
  }
  function addLog(t, keep) {
    if (keep) memPush(Date.now(), t);
    logs.unshift({ t: Date.now(), x: t });
    logs.splice(0, 80);
    const box = document.getElementById("log");
    box.replaceChildren(...logs.slice(0, 12).map(l => {
      const d = document.createElement("div"); d.textContent = "· " + l.x; return d;
    }));
  }
  const chBtn = document.getElementById("clearhist");
  let chArmed = 0;
  function chLabel() { chBtn.textContent = t("hist_clear"); }
  chLabel();
  chBtn.addEventListener("click", async () => {
    if (!chArmed) {                       // two-tap confirm, 3s fuse
      chArmed = Date.now(); chBtn.textContent = t("hist_sure");
      setTimeout(() => { if (chArmed && Date.now() - chArmed > 3000) { chArmed = 0; chLabel(); } }, 3100);
      return;
    }
    chArmed = 0; chLabel();
    memLog = [];
    try { localStorage.removeItem(LKEY); localStorage.setItem("koaiLogCut-" + profile, Date.now()); } catch (e) {}
    try { await fetch("/log/clear", { method: "POST", headers: { "Content-Type": "application/json" },
                                      body: JSON.stringify({ profile: profile }) }); } catch (e) {}
    renderHistory();
  });

  function renderHistory() {
    const box = document.getElementById("histlist");
    if (!memLog.length) { box.textContent = t("no_log"); return; }
    box.replaceChildren(...memLog.map(l => {
      const d = document.createElement("div");
      const ts = document.createElement("span");
      ts.style.color = "#554d60";
      const dt = new Date(l.t);
      ts.textContent = String(dt.getHours()).padStart(2, "0") + ":" + String(dt.getMinutes()).padStart(2, "0") + " ";
      d.append(ts, document.createTextNode(l.x));
      return d;
    }));
  }

  // --- voice & subtitles (server wav if bridge synthesized one, else device voice) ---
  const sub = document.getElementById("sub");
  const sayQ = [];
  function playAudio(url) {
    return new Promise(res => {
      const a = new Audio(url);
      let done = false;
      const finish = ok => { if (!done) { done = true; res(ok); } };
      a.onended = () => finish(true); a.onerror = () => finish(false);
      a.play().catch(() => finish(false));
      setTimeout(() => finish(a.currentTime > 0), 120000);   // stuck watchdog
    });
  }
  // iOS 18 refuses later play() of fresh Audio() objects even after unlock —
  // the blessed path is a gesture-unlocked AudioContext (unlock the ACTX inside the tap).
  let actx = null;
  async function playWAV(url) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error("no webaudio");
    actx = actx || new AC();
    if (actx.state !== "running") { try { await actx.resume(); } catch (e) {} }
    if (actx.state !== "running") throw new Error("ctx suspended");
    const r = await fetch(url);
    if (!r.ok) throw new Error("audio http " + r.status);
    const buf = await actx.decodeAudioData(await r.arrayBuffer());
    await new Promise((res, rej) => {
      const src = actx.createBufferSource();
      src.buffer = buf; src.connect(actx.destination);
      src.onended = res;
      try { src.start(0); } catch (e) { rej(e); }
      setTimeout(res, buf.duration * 1000 + 8000);   // onended can vanish on iOS
    });
  }
  function deviceSay(text) {
    return new Promise(res => {
      if (!("speechSynthesis" in window)) {
        setTimeout(res, Math.min(8000, 1500 + text.length * 150)); return;
      }
      const u = new SpeechSynthesisUtterance(text);
      u.lang = langPref; if (voicePref) u.voice = voicePref;
      let hung = false;
      u.onend = u.onerror = () => { hung = true; res(); };
      try { speechSynthesis.speak(u); } catch (e) { res(); return; }
      setTimeout(() => { if (!hung) { try { speechSynthesis.cancel(); } catch (e) {} res(); } },
                 3000 + text.length * 220);
    });
  }
  (async function sayLoop() {
    for (;;) {
      const item = sayQ.shift();
      if (!item) { await new Promise(r => setTimeout(r, 250)); continue; }
      sub.textContent = item.text;
      document.body.dataset.state = "talking";
      document.getElementById("glyph").textContent = glyphs.talking;
      if (item.audio) {
        let played = false;
        try { played = await Promise.race([playAudio(item.audio), new Promise(r => setTimeout(() => r(false), 6000))]); }
        catch (e) { played = false; }
        if (!played) {
          try { await playWAV(item.audio); played = true; } catch (e) { played = false; }
        }
        if (!played) {
          beacon("playfail:" + item.audio + (mediaUnlocked ? "" : " (locked)"));
          if (!mediaUnlocked) {                      // iOS: text already on screen; sing it after the tap
            if (!greetPending.length) addLog(t("tap_sound"));
            greetPending.push(item);
          } else await deviceSay(item.text);
        }
      } else if (mediaUnlocked || !item.audio) await deviceSay(item.text);
      else if (!mediaUnlocked) { if (!greetPending.length) addLog(t("tap_sound")); greetPending.push(item); }
      // subtitle STAYS until next exchange — owner field test 12-26: vanishing = "no response"
      setState("idle");
    }
  })();

  // bridge traffic: events ride a server-held long-poll (wake = push, not poll);
  // vitals keep a slow 30s beat; state watchdog is local.
  let evMiss = 0;
  async function eventsLoop() {
    for (;;) {
      try {
        const ev = await (await fetch("/events?since=" + lastEvent + "&wait=30")).json();
        evMiss = 0;
        const evl = ev.events || [];
        if (ev.gap && !firstLoad) firstLoad = true;   // missed events fell off the ring: re-seed next round
        if (firstLoad) {
          let last = "";
          const logCut = +(localStorage.getItem("koaiLogCut-" + profile) || 0);
          for (const e of evl) { lastEvent = Math.max(lastEvent, e.id);
            if (e.text && (e.t || 0) * 1000 >= logCut) { addLog(e.text, true); last = e.text; } }
          if (last) sub.textContent = last;
          firstLoad = false;
        } else for (const e of evl) {
          lastEvent = Math.max(lastEvent, e.id);
          if (e.wear) continue;                      // outfit events parked until images return
          if (e.state === "talking" || e.state === "alarm") awaiting = false;
          if (e.text) { addLog(e.text, true); sayQ.push({ text: e.text, audio: e.audio }); }
          else {
            const map = { thinking: 15000, talking: 20000, affection: 12000, alarm: 30000, idle: 0 };
            setState(e.state in glyphs ? e.state : "idle", e.hold || map[e.state] || 8000);
          }
        }
      } catch (e) {
        if (++evMiss >= 3) setState("alarm");        // bridge down: alarm within ~8s, like the old poll
        await new Promise(r => setTimeout(r, 2500));
      }
    }
  }
  async function vitalsBeat() {
    try {
      const s = await (await fetch("/status.json")).json();
      missCount = 0;
      vitals = s.vitals || [];
      if (vitals.some(v => !v.ok) && state !== "asleep") setState("alarm", 30000);
      sheetStatus();
    } catch (e) {
      if (++missCount >= 3) setState("alarm");
    }
  }
  setInterval(vitalsBeat, 30000); vitalsBeat();
  setInterval(() => { if (Date.now() > stateUntil && state !== "idle") setState("idle"); }, 1000);
  eventsLoop();

  // --- 資訊欄 card: live clock ---
  (function clock() {
    const d = new Date();
    const wk = "日一二三四五六"[d.getDay()];
    document.getElementById("clock").innerHTML =
      String(d.getHours()).padStart(2, "0") + '<span class="cln">:</span>' + String(d.getMinutes()).padStart(2, "0");
    document.getElementById("today").textContent =
      isCJK() ? (d.getFullYear() + "年" + (d.getMonth() + 1) + "月" + d.getDate() + "日 星期" + wk +
                 " · " + String(d.getSeconds()).padStart(2, "0") + "秒")
              : window.KOAI_LANG === "ja" ? (d.getFullYear() + "年" + (d.getMonth() + 1) + "月" + d.getDate() + "日 " + "日月火水木金土"[d.getDay()] +
                 "曜日 · " + String(d.getSeconds()).padStart(2, "0") + "秒")
              : (["Sun","Mon","Tue","Wed","Thu","Fri","Sat"][d.getDay()] + " " +
                 (d.getMonth() + 1) + "/" + d.getDate() + " · " + String(d.getSeconds()).padStart(2, "0") + "s");
    setTimeout(clock, 1000);
  })();

  // ---- Web Push: replies survive the locked screen (iOS >= 16.4 home-screen PWA) ----
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  function u8FromB64(s) {
    s += "=".slice((s.length + 3) % 4);
    return Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  }
  let pushTried = 0;
  async function pushTry(ask) {
    try {
      if (!("PushManager" in window) || !("serviceWorker" in navigator)) return;
      const perm = Notification.permission;
      if (perm === "default") {
        if (!ask) return;
        try { await Notification.requestPermission(); } catch (e) { return; }
      }
      if (Notification.permission !== "granted") return;
      const pk = await (await fetch("/push/pubkey")).json();
      if (!pk.key) return;
      const reg = await navigator.serviceWorker.getRegistration("/sw.js") ||
                  await navigator.serviceWorker.register("/sw.js");
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: u8FromB64(pk.key) });
      const j = sub.toJSON();
      await fetch("/push/subscribe", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint: j.endpoint, p256dh: (j.keys || {}).p256dh, auth: (j.keys || {}).auth, profile })
      });
    } catch (e) {
      setTimeout(() => { try { pushTry(false); } catch (_) {} }, 4000);   // SW still booting — one patient retry
    }
  }
  navigator.serviceWorker.addEventListener("message", (m) => {
    if (m.data && m.data.koaiPush) window.__koaiPush = m.data.koaiPush;
  });
  pushTry(false);                       // silent reconnect where permission already lives
  document.addEventListener("pointerdown", () => {
    const now = Date.now();
    if (now - pushTried > 30000) { pushTried = now; pushTry(true); }   // one knock per tap-storm
  }, { passive: true });


  // --- 資訊欄 cards: weather & calendar (bridge-proxied, cached server-side) ---
  async function loadCards() {
    try {
      const w = await (await fetch("/weather")).json();
      document.getElementById("wt").innerHTML = w.ok ?
        (w.city ? '<div style="opacity:.72;letter-spacing:.25em;font-size:1.05em">📍 ' + esc(w.city) + '</div>' : '') +
        '<div class="hero2">' + w.icon + " " + Math.round(w.temp) + "°</div>" +
        "<div>" + (w.code != null ? t("wx_" + w.code) : w.desc) + "<br>" + t("w_feels") + " " + Math.round(w.feels) + "° · " + t("w_hum") + " " + w.hum + "% · " + t("w_wind") + " " +
        Math.round(w.wind) + " km/h<br>" + t("w_today") + " " + Math.round(w.lo) + "° ~ " + Math.round(w.hi) + "°</div>" +
        (w.next6 && w.next6.length ?
          '<div style="display:flex;justify-content:space-between;margin-top:1.6vmin;opacity:.9">' +
          w.next6.map(x => '<div style="text-align:center"><div style="opacity:.6;font-size:.8em">' +
            (isCJK() ? x.h + '時' : x.h + ':00') + '</div><div>' + x.ic + "</div><div><b>" + Math.round(x.t) + "°</b>" +
            (x.pop >= 20 ? '<div style="font-size:.75em;color:#7ec8ff">💧' + x.pop + "%</div>" : "") +
            "</div></div>").join("") + "</div>" : "")
        : (w.msg || "—");
    } catch (e) {}
    try {
      const c = await (await fetch("/calendar")).json();
      const box = document.getElementById("calbody");
      if (!c.ok) { box.classList.remove("ev"); box.textContent = c.msg || "—"; }
      else if (!c.events.length) { box.classList.remove("ev"); box.textContent = t("w_calm"); }
      else {
        box.classList.add("ev");
        box.replaceChildren(...c.events.map(e => {
          const d = document.createElement("div");
          const b = document.createElement("b");
          b.textContent = e.when;
          d.append(b, document.createTextNode(e.what));
          return d;
        }));
      }
    } catch (e) {}
    setTimeout(loadCards, 15 * 60 * 1000);
  }
  // --- page open: roll-call — host face greets, then every profile says one line in her/his own voice ---
  const greetPending = [];
  async function greet() {
    // every load (refresh included) must greet with real voice; only a soul-swap reload
    // greets with the new face alone — one hello, not a six-gun volley
    const list = [profile];   // one face, one hello (owner 12-29 pick: 干脆, no six-gun volley)
    beacon("greet:start n=1" + (mediaUnlocked ? " unlocked" : " locked"));
    sub.textContent = t("waking");   // honest feedback beats 11 silent seconds
    // refresh/swap: greet text + generation run automatically, never waiting for a tap.
    // (iOS law: only the SOUND itself needs one touch — failed audio auto-replays on first touch.)
    for (const name of list) {
      try {
        const g = await (await fetch("/greeting?profile=" + encodeURIComponent(name))).json();
        if (!g.text) continue;
        const line = list.length > 1 ? name.charAt(0).toUpperCase() + name.slice(1) + "：" + g.text : g.text;
        sayQ.push({ text: line, audio: g.audio });
      } catch (e) { beacon("greet:fail " + name + " " + e); }
    }
    beacon("greet:done pushed=" + (sayQ.length + greetPending.length));
  }
  document.addEventListener("pointerdown", () => {
    unlockMedia();
    while (greetPending.length) sayQ.push(greetPending.shift());
  });
  // greeting-on-page-open retired (owner 1-1: 太煩人了) — greet() kept as spare for a future opt-in

  setTimeout(function () {        // after a swipe-swap, the new face enters from the far side
    let dir = null;
    try { dir = sessionStorage.getItem("koaiSwapDir"); if (dir) sessionStorage.removeItem("koaiSwapDir"); } catch (e) {}
    if (!dir) return;
    const from = dir === "left" ? 90 : -90;
    badge.animate([{ transform: "translateX(" + from + "px)", opacity: 0 },
                   { transform: "translateX(0)", opacity: 1 }],
                  { duration: 340, easing: "cubic-bezier(.2,1.2,.4,1)" });
  }, 0);                          // deferred: badge const isn't initialized until later in this file
  // --- 資訊欄 card: system load (CPU / RAM / VRAM x8) ---
  async function loadLoad() {
    const el = document.getElementById("loadbody");
    if (!el) return;
    try {
      const v = await (await fetch("/vitals")).json();
      const lv = p => p > 85 ? " lv-hot" : p >= 60 ? " lv-warn" : " lv-ok";
      const bar = pct => '<div class="lbar' + lv(pct) + '"><i style="width:' + Math.max(0, Math.min(100, pct)) + '%"></i></div>';
      const pct = v.cpu || 0, memPct = v.mem_total ? v.mem_used / v.mem_total * 100 : 0;
      let h = '<div>🧮 CPU <b>' + Math.round(pct) + '%</b></div>' + bar(pct, pct > 85) +
              '<div>🧠 RAM <b>' + v.mem_used + " / " + v.mem_total + " G</b></div>" + bar(memPct, memPct > 90);
      if (v.gpus && v.gpus.length) {
        if (v.gpus.length === 1) {
          const g = v.gpus[0], memPct = g.mtot ? g.mem / g.mtot * 100 : 0;
          h += '<div>🎮 VRAM <b>' + g.mem + " / " + g.mtot + " G</b> " + Math.round(memPct) + "%</div>" + bar(memPct);
          if (g.temp != null) h += '<div>🌡 ' + t('l_temp') + ' <b>' + Math.round(g.temp) + "°C</b></div>" + bar(g.temp);   // 0-100°C maps straight onto the bar
          if (g.power != null && g.plimit) h += '<div>🔌 ' + t('l_power') + ' <b>' + g.power + " / " + g.plimit + " W</b></div>" + bar(g.power / g.plimit * 100);
        } else {
          const used = v.gpus.reduce((a, g) => a + g.mem, 0), tot = v.gpus.reduce((a, g) => a + g.mtot, 0);
          h += '<div>🎮 VRAM <b>' + used.toFixed(1) + " / " + tot.toFixed(0) + " G</b> · " + v.gpus.length + " cards</div><div class='lgpu'>";
          for (const g of v.gpus) {
            const gp = g.mtot ? g.mem / g.mtot * 100 : 0;
            h += '<div>G' + g.i + ' ' + Math.round(gp) + "%" + (g.temp != null ? " · " + Math.round(g.temp) + "°C" : "") +
                 '<div class="lbar gbar' + lv(gp) + '"><i style="width:' + gp + '%"></i></div>' +
                 '<div style="opacity:.7">' + g.mem + "/" + g.mtot + "G · core " + g.util + "%</div></div>";
          }
          h += "</div>";
        }
      }
      el.innerHTML = h;
    } catch (e) { el.textContent = t("load_fail"); }
  }
  // --- 資訊欄 card: model efficiency (engine-agnostic wording) ---
  async function loadPerf() {
    const el = document.getElementById("perfbody");
    if (!el) return;
    try {
      const v = await (await fetch("/efficiency")).json();
      if (!v.up) {
        el.innerHTML = v.agent
          ? '<div>' + t('agent_shell') + esc(v.shell || "agent") + (v.handle ? "（" + esc(String(v.handle).split(" ")[0]) + "）" : "") + "</div>" +
            '<div style="opacity:.6">' + t("agent_none") + ''
          : t("no_reply");
        return;
      }
      const lv = p => p > 85 ? " lv-hot" : p >= 60 ? " lv-warn" : " lv-ok";
      const bar = pct => '<div class="lbar' + lv(pct) + '"><i style="width:' + Math.max(0, Math.min(100, pct)) + '%"></i></div>';
      let h = '<div style="opacity:.75">' + (v.engine ? esc(v.engine) : t("l_engine")) +
              (v.state ? " · " + (v.state === "idle" ? t("l_idle") : t("l_up")) : "") + "</div>" +
              '<div style="opacity:.75">' + esc(v.model || "?") + "</div>";
      const kfmt = n => n >= 10000 ? (n / 1000).toFixed(0) + "k" : Math.round(n);
      const tk = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1) + "k" : Math.round(n || 0);
      if (v.fill_tps) h += '<div>⚡ ' + t('l_prefill') + ' <b>' + kfmt(v.fill_tps) + " tok/s</b></div>";
      if (v.gen_tps)  h += '<div>✍ ' + t('l_gen') + ' <b>' + kfmt(v.gen_tps) + " tok/s</b></div>";
      let kp = null;
      if (v.kv_pct != null) kp = v.kv_pct;
      else if (v.kv_used != null && v.kv_cap) kp = v.kv_used / v.kv_cap * 100;
      if (kp != null)
        h += '<div>📦 ' + t('l_kv') + ' <b>' + kp.toFixed(1) + "%</b>" +
             (v.kv_used != null ? "（" + tk(v.kv_used) + " / " + tk(v.kv_cap) + " tok）" : "") + "</div>";
      if (v.hit_rate != null) h += '<div>🎯 ' + t('l_hit') + ' <b>' + Math.round(v.hit_rate * 100) + "%</b></div>";
      if (v.ttft_s != null) h += '<div>⏱ ' + t('l_ttft') + ' <b>' + v.ttft_s + " s</b></div>";
      if (v.day) h += '<div>📒 ' + t('l_today') + ' <b>' + tk(v.day.tokens) + "</b></div>";
      el.innerHTML = h;
    } catch (e) { el.textContent = t("perf_fail"); }
  }
  setInterval(loadPerf, 1000); loadPerf();
  // info column closed loop: a swipe past either end wraps to the other
  (function infoLoop() {
    const ic = document.getElementById("info");
    if (!ic) return;
    let x0 = 0, y0 = 0;
    ic.addEventListener("touchstart", e => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
    ic.addEventListener("touchend", e => {
      const dx = (e.changedTouches[0] || {}).clientX - x0;
      const dy = (e.changedTouches[0] || {}).clientY - y0;
      const hMode = ic.scrollWidth > ic.clientWidth + 2;   // portrait: horizontal stream; landscape: vertical
      const atEnd = hMode ? ic.scrollLeft >= ic.scrollWidth - ic.clientWidth - 2
                          : ic.scrollTop >= ic.scrollHeight - ic.clientHeight - 2;
      const atStart = hMode ? ic.scrollLeft <= 2 : ic.scrollTop <= 2;
      const past = hMode ? 50 : 60;
      // behavior:"auto" on purpose — Chromium snaps swallow smooth jumps on snap-mandatory scrollers
      if (dx < -past && atEnd) ic.scrollTo(hMode ? { left: 0 } : { top: 0 });
      else if ((hMode ? dx : dy) > past && atStart)
        ic.scrollTo(hMode ? { left: ic.scrollWidth } : { top: ic.scrollHeight });
    }, { passive: true });
  })();
  setInterval(loadLoad, 1000); loadLoad();
  loadCards();

  // --- 代理欄 gesture: landscape swipe ↕ / portrait swipe ↔ = swap soul ---
  function swapTo(name, dir) {
    const w = document.getElementById("wash");
    w.style.opacity = 1;
    try { sessionStorage.setItem("koaiSwap", "1");
          if (dir) sessionStorage.setItem("koaiSwapDir", dir); } catch (e) {}
    setTimeout(() => {
      const q = new URLSearchParams(qs); q.set("profile", name);
      location.search = "?" + q.toString();
    }, 480);
  }
  (function () {
    const el = document.getElementById("agent");
    let x0 = null, y0 = null;
    el.addEventListener("touchstart", e => {
      x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
    }, { passive: true });
    el.addEventListener("touchend", e => {
      if (y0 === null || profiles.length < 2) return;
      const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
      x0 = y0 = null;
      // 豎屏走橫軸、橫屏走縱軸——軸向取決於面板枱面方向
      const portrait = matchMedia("(orientation:portrait)").matches;
      const fwd = portrait ? dx < -60 : dy < -60;      // 左/上 = 下一魂
      const back = portrait ? dx > 60 : dy > 60;       // 右/下 = 上一魂
      if (!fwd && !back) return;
      const i = profiles.indexOf(profile);
      swapTo(profiles[(i + (fwd ? 1 : profiles.length - 1)) % profiles.length]);
    }, { passive: true });
  })();

  // --- 毛玻璃 edge overlays ---
  function bindEdge(edgeId, panelId, dir) {
    const edge = document.getElementById(edgeId), panel = document.getElementById(panelId);
    let y0 = null;
    edge.addEventListener("touchstart", e => { y0 = e.touches[0].clientY; }, { passive: true });
    edge.addEventListener("touchmove", e => {
      if (y0 === null) return;
      const dy = e.touches[0].clientY - y0;
      if (dy * dir > 40) { panel.classList.add("open"); y0 = null;
        if (panelId === "histo") { renderHistory(); pullLog(); }
        }
    }, { passive: true });
    edge.addEventListener("touchend", () => { y0 = null; }, { passive: true });
    panel.querySelector(".closer").addEventListener("click", () => panel.classList.remove("open"));
    panel.addEventListener("click", e => { if (e.target === panel) panel.classList.remove("open"); });
  }
  bindEdge("edge-top", "histo", 1);     // top edge, drag DOWN
  // bottom edge opens her settings full-screen — mini console retired (owner design: one home per fact)
  const OKEY = { llm: "o_brain", stt: "o_ear", tts: "o_mouth", vlm: "o_eye", image: "o_art", agent: "o_agent" };
  const sheet = document.getElementById("sheet");
  let sheetLoaded = false;
  function sheetStatus() {
    const bad = vitals.filter(v => !v.ok);
    const el = document.getElementById("sheetstatus");
    if (!el) return;
    el.className = bad.length || !vitals.length ? "xv" : "ov";
    el.textContent = !vitals.length ? t("no_beat")
      : bad.length ? t("bad_pre") + bad.map(v => t(OKEY[v.name] || "o_brain")).join(", ")
      : t("ok_all");
  }
  // grabber pills: show themselves on wake/touch, sleep after use (owner: most of the time invisible)
  const pillT = document.getElementById("pill-top"), pillB = document.getElementById("pill-bot");
  let pillTimer = 0;
  function pillWake(ms) {
    pillT.classList.add("awake"); pillB.classList.add("awake");
    clearTimeout(pillTimer);
    pillTimer = setTimeout(() => { pillT.classList.remove("awake"); pillB.classList.remove("awake"); }, ms || 3500);
  }
  pillT.addEventListener("click", () => { renderHistory(); pullLog(); document.getElementById("histo").classList.add("open"); pillWake(); });
  pillB.addEventListener("click", () => { openSheet(); pillWake(1500); });
  document.addEventListener("pointerdown", () => pillWake(), { passive: true });
  document.getElementById("info").addEventListener("scroll", () => pillWake(2000), { passive: true });

  function openSheet() {
    if (!sheetLoaded) { document.getElementById("sheetframe").src = "/settings.html"; sheetLoaded = true; }
    sheet.classList.add("open");
    history.pushState({ sheet: 1 }, "");
    sheetStatus();
  }
  function closeSheet() { sheet.classList.remove("open"); pillWake(4000); }
  document.getElementById("sheetclose").addEventListener("click", closeSheet);
  addEventListener("popstate", () => sheet.classList.remove("open"));
  (() => { const z = document.getElementById("edge-bot"); let y0 = null;
    z.addEventListener("touchstart", e => { y0 = e.touches[0].clientY; }, { passive: true });
    z.addEventListener("touchmove", e => {
      if (y0 != null && y0 - e.touches[0].clientY > 40) { y0 = null; openSheet(); }
    }, { passive: true });
  })();
  (() => { const bar = document.getElementById("sheetbar"); let y0 = null;
    bar.addEventListener("touchstart", e => { y0 = e.touches[0].clientY; }, { passive: true });
    bar.addEventListener("touchmove", e => {
      if (y0 != null && e.touches[0].clientY - y0 > 60) { y0 = null; closeSheet(); }
    }, { passive: true });
  })();

  // --- talking to her: voice only now (text chat lives in MCP/koai_say) ---
  let awaiting = false;
  async function sendText(text) {
    if (!text) return;
    if (awaiting) { addLog(t("busy_once")); return; }
    lastAct = Date.now();
    addLog("\u00bb " + text, true);
    sub.textContent = "";           // wipe her previous line when a new exchange starts
    awaiting = true;
    setTimeout(() => { awaiting = false; }, 180000);   // safety unlock
    setState("thinking", 60000);
    try {
      await fetch("/chat", { method: "POST", headers: { "Content-Type": "application/json" },
                             body: JSON.stringify({ text, profile }) });
    } catch (e) { addLog(t("busy_brain")); awaiting = false; }
  }

  // --- ears: tap the face to talk (record -> /stt -> /chat) ---
  let rec = null, chunks = [], tapTimer = null, taps = 0, petTimer = null, petted = false;
  async function startTalk() {
    if (rec) { rec.stop(); return; }           // second tap stops early
    if (awaiting) { addLog(t("busy_wait")); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { setState("alarm", 3000); addLog(t("no_mic")); return; }
    try { rec = new MediaRecorder(stream); }
    catch (e) { stream.getTracks().forEach(t => t.stop()); rec = null; return; }
    chunks = [];
    rec.ondataavailable = e => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
      rec = null;
      if (blob.size < 4000) return;            // too short to be a word
      setState("thinking");
      addLog(t("dictating"));
      try {
        const wav = await toWav16k(blob);
        const r = await (await fetch("/stt", { method: "POST",
          headers: { "Content-Type": "audio/wav" }, body: wav })).json();
        if (r.error) { addLog(t("ear_fail") + r.error); beacon("sttfail:" + r.error); return; }
        if (r.text && r.text.trim()) sendText(r.text.trim());
        else addLog(t("unclear"));
      } catch (e) { addLog(t("ear_fail") + e); beacon("sttfail:" + e); }
    };
    rec.start();
    addLog(t("listening"));
    setTimeout(() => { if (rec) rec.stop(); }, 8000);   // hard cap
  }

  async function toWav16k(blob) {
    const buf = await new Response(blob).arrayBuffer();
    const decoded = await new Promise((res, rej) => {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      ctx.decodeAudioData(buf, res, rej);
    });
    const rate = 16000;
    const off = new OfflineAudioContext(1, Math.ceil(decoded.duration * rate), rate);
    const src = off.createBufferSource(); src.buffer = decoded; src.connect(off.destination); src.start();
    const rendered = await off.startRendering();
    const pcm = rendered.getChannelData(0);
    const wav = new DataView(new ArrayBuffer(44 + pcm.length * 2));
    const wstr = (o, s) => { for (let i = 0; i < s.length; i++) wav.setUint8(o + i, s.charCodeAt(i)); };
    wstr(0, "RIFF"); wav.setUint32(4, 36 + pcm.length * 2, true); wstr(8, "WAVEfmt ");
    wav.setUint32(16, 16, true); wav.setUint16(20, 1, true); wav.setUint16(22, 1, true);
    wav.setUint32(24, rate, true); wav.setUint32(28, rate * 2, true); wav.setUint16(32, 2, true);
    wav.setUint16(34, 16, true); wstr(36, "data"); wav.setUint32(40, pcm.length * 2, true);
    for (let i = 0; i < pcm.length; i++) {
      const v = Math.max(-1, Math.min(1, pcm[i]));
      wav.setInt16(44 + i * 2, v < 0 ? v * 32768 : v * 32767, true);
    }
    return wav.buffer;
  }

  // --- eyes: double-tap opens self-drawn camera session, sends last frame home ---
  let eyeStream = null;
  async function toggleEyes() {
    const cam = document.getElementById("cam");
    const vs = document.getElementById("vid");
    if (eyeStream) { eyeStream.getTracks().forEach(t => t.stop()); eyeStream = null; cam.style.display = "none"; return; }
    try {
      eyeStream = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 } });
      vs.srcObject = eyeStream; cam.style.display = "flex";
      vs.addEventListener("loadedmetadata", () => vs.play(), { once: true });
      addLog(t("eyes_open"));
    } catch (e) { addLog(t("eye_fail") + e); }
  }
  document.getElementById("camclose").addEventListener("click", async () => {
    const vs = document.getElementById("vid");
    if (eyeStream && vs.videoWidth) {           // snapshot the frame before closing
      const c = document.createElement("canvas");
      c.width = 1280; c.height = 720;
      c.getContext("2d").drawImage(vs, 0, 0, c.width, c.height);
      const b64 = c.toDataURL("image/jpeg", 0.7).split(",")[1];
      try { await fetch("/snapshot", { method: "POST", headers: { "Content-Type": "application/json" },
                                       body: JSON.stringify({ b64 }) }); addLog(t("glanced")); } catch (e) {}
    }
    toggleEyes();
  });

  // --- badge gestures: single = talk, double = eyes, long = pet ---
  const badge = document.getElementById("badge");
  let dxNow = 0, dragging = false;
  badge.addEventListener("touchstart", e => {
    dxNow = 0; dragging = false;
    const t = e.touches[0]; badge._x0 = t.clientX; badge._y0 = t.clientY;
  }, { passive: true });
  badge.addEventListener("touchmove", e => {
    const dx = e.touches[0].clientX - badge._x0, dy = e.touches[0].clientY - badge._y0;
    if (!dragging && Math.abs(dx) > 24 && Math.abs(dx) > Math.abs(dy) * 1.4) dragging = true;
    if (!dragging) return;
    dxNow = Math.max(-120, Math.min(120, dx * 0.7));
    badge.style.transition = "none";
    badge.style.transform = "translateX(" + dxNow + "px) rotate(" + (dxNow / 26) + "deg)";
    badge.style.opacity = String(1 - Math.abs(dxNow) / 260);
  }, { passive: true });
  function badgeRelease(e) {
    if (!dragging) return;
    dragging = false;
    e.stopPropagation();                        // the avatar swipe must not double-fire the panel swipe
    const go = dxNow < -70 ? "left" : dxNow > 70 ? "right" : "";
    badge._swiped = true;
    setTimeout(() => { badge._swiped = false; }, 400);
    if (!go) {                                  // not far enough — spring back
      badge.style.transition = "transform .25s cubic-bezier(.2,1.4,.4,1), opacity .25s";
      badge.style.transform = ""; badge.style.opacity = "";
      return;
    }
    if (profiles.length < 2) return;
    const i = profiles.indexOf(profile);
    const next = profiles[(i + (go === "left" ? 1 : profiles.length - 1)) % profiles.length];
    try { sessionStorage.setItem("koaiSwapDir", go); } catch (err) {}
    badge.animate([{ transform: badge.style.transform, opacity: badge.style.opacity },
                   { transform: "translateX(" + (go === "left" ? -160 : 160) + "px) rotate(" + (go === "left" ? -14 : 14) + "deg)", opacity: 0 }],
                  { duration: 260, easing: "ease-in", fill: "forwards" });
    setTimeout(() => swapTo(next, go), 200);
  }
  badge.addEventListener("touchend", badgeRelease, { passive: false });
  badge.addEventListener("touchcancel", () => {
    if (!dragging) return; dragging = false;
    badge.style.transition = "transform .25s cubic-bezier(.2,1.4,.4,1), opacity .25s";
    badge.style.transform = ""; badge.style.opacity = "";
  }, { passive: true });
  badge.addEventListener("click", () => {
    lastAct = Date.now();
    if (petted) { petted = false; return; }     // long-press already handled it
    if (badge._swiped) return;                  // a swipe is not a tap
    taps++;
    if (taps === 1) { tapTimer = setTimeout(() => { taps = 0; startTalk(); }, 280); }
    else if (taps === 2) { clearTimeout(tapTimer); taps = 0; toggleEyes(); }
  });
  badge.addEventListener("touchstart", () => {
    petTimer = setTimeout(() => {
      petted = true; taps = 0; clearTimeout(tapTimer);
      setState("affection", 8000);
      fetch("/event", { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ state: "affection" }) }).catch(() => {});
    }, 650);
  }, { passive: true });
  ["touchend", "touchmove", "touchcancel"].forEach(ev =>
    badge.addEventListener(ev, () => clearTimeout(petTimer), { passive: true }));

  // iOS/Safari media unlock: first touch lets her speak without a gesture later.
  // var, NOT let: greet() reads it before this line runs (hoist-safe by design).
  var mediaUnlocked = false;
  function unlockMedia() {
    mediaUnlocked = true;
    try {                                    // the gesture that matters: wake the AudioContext HERE
      const AC = window.AudioContext || window.webkitAudioContext;
      actx = actx || (AC && new AC());
      if (actx && actx.state !== "running") actx.resume().catch(() => {});
    } catch (e) {}
    try {
      const a = new Audio("data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA");
      a.play().catch(() => {});
    } catch (e) {}
  }

  // voices list loads late on some browsers — re-resolve the profile voice when it arrives
  if ("speechSynthesis" in window) {
    speechSynthesis.onvoiceschanged = () => {
      try {
        fetch("/profiles/" + profile + ".json").then(r => r.json()).then(p => {
          if (p.voice) voicePref = (speechSynthesis.getVoices() || []).find(v => v.name.includes(p.voice)) || voicePref;
        }).catch(() => {});
      } catch (e) {}
    };
  }

  // Wake Lock: the face refuses to sleep while it watches the desk.
  (async () => {
    try {
      await navigator.wakeLock.request("screen");
      document.addEventListener("visibilitychange", async () => {
        if (document.visibilityState === "visible") { try { await navigator.wakeLock.request("screen"); } catch (e) {} }
      });
    } catch (e) {}      // iOS may refuse; screen can still dim — honest limitation
  })();

  // asleep after 10 min of nothing
  setInterval(() => {
    if (Date.now() - lastAct > 10 * 60 * 1000 && state === "idle") setState("asleep", 1e12);
  }, 30000);
  addEventListener("pointerdown", () => { unlockMedia(); lastAct = Date.now(); if (state === "asleep") setState("affection", 8000); });
})();
