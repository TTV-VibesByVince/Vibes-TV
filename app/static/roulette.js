/* The roulette (see roulette.py, which runs the game). Used by the stream overlay,
   the standalone /roulette page and the TV:

     Roulette.mount(host)       once: the lobby, the reel and the win, centred in host
     Roulette.update(msg)       every {"type": "roulette"} message from the server
     Roulette.tv(host, ev)      the TV's winner card ({"type": "roulette_win"})
     Roulette.tvHide()

   The server decides everything, including the winner and the whole reel; this
   only draws it. The reel's position comes from how long it has been spinning,
   so every screen (and one that reloads mid-spin) shows the same thing. */
const Roulette = (() => {
  const TW = '<svg viewBox="0 0 24 24"><path d="M11.57 4.71h1.72v5.15h-1.72zm4.72 0H18v5.15h-1.71zM6 0 1.71 4.29v15.42h5.15V24l4.28-4.29h3.43L22.29 12V0zm14.57 11.14-3.43 3.43h-3.43l-3 3v-3H6.86V1.71h13.71Z"/></svg>';
  const TT = '<svg viewBox="0 0 24 24"><path d="M19.6 6.7a4.8 4.8 0 0 1-3.8-4.2V2h-3.4v13.6a2.9 2.9 0 1 1-2-2.7V9.4a6.3 6.3 0 1 0 5.4 6.2V8.7a8.2 8.2 0 0 0 4.8 1.5V6.8l-1-.1Z"/></svg>';
  const GIFT = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7h-2.2A3 3 0 0 0 12 3.8 3 3 0 0 0 6.2 7H4a1 1 0 0 0-1 1v3a1 1 0 0 0 1 1h1v8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8h1a1 1 0 0 0 1-1V8a1 1 0 0 0-1-1Zm-6.5-1.7a1.3 1.3 0 1 1 1.3 1.7H13a2.6 2.6 0 0 1 .5-1.7ZM9.2 5a1.3 1.3 0 0 1 1.3 2H9.2a1.3 1.3 0 0 1 0-2ZM11 19H7v-7h4Zm0-9H5V9h6Zm6 9h-4v-7h4Zm2-9h-6V9h6Z"/></svg>';
  const SWEEP = ["#a855f7", "#ec4899", "#22d3ee"], GOLD = ["#ffd24a", "#f59e0b", "#fff3b0"];
  const STEP = 144, TOKEN = 124, C = 2 * Math.PI * 46;
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const color = c => /^#?[0-9a-f]{6}$/i.test(c || "") ? "#" + c.replace("#", "") : "#a855f7";
  const pic = p => p.avatar || avatarSrc({ avatar: "", display_name: p.name });
  const mark = p => `<i class="${p.platform === "tiktok" ? "tt" : "tw"}">${p.platform === "tiktok" ? TT : TW}</i>`;
  const tok = (p, cls = "") => `<div class="rltok ${cls}" style="--k:${color(p.color)};background-image:url('${esc(pic(p))}')"><span class="shine"></span>${mark(p)}</div>`;

  function css() {
    if (document.getElementById("rl-css")) return;
    const s = document.createElement("style");
    s.id = "rl-css";
    s.textContent = `
@property --c1 { syntax: "<color>"; inherits: true; initial-value: #a855f7; }
@property --c2 { syntax: "<color>"; inherits: true; initial-value: #ec4899; }
@property --c3 { syntax: "<color>"; inherits: true; initial-value: #22d3ee; }
#rl { position: absolute; left: 50%; top: 50%; width: 980px; height: 520px; margin: -260px 0 0 -490px; transform: scale(var(--rls, 1)); z-index: 30;
  font-family: "Poppins", "Outfit", sans-serif; color: #fff; pointer-events: none; transition: opacity .5s, --c1 .7s, --c2 .7s, --c3 .7s; }
#rl.off { opacity: 0; }
#rl .ring { position: relative; }
#rl .ring::before { content: ""; position: absolute; inset: 0; padding: 4px; border-radius: inherit; pointer-events: none; z-index: 3;
  background: linear-gradient(90deg, var(--c1), var(--c2), var(--c3), var(--c1)) 0 0 / 300% 100%; animation: rlflow 5s linear infinite;
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite: xor; mask: linear-gradient(#000 0 0) content-box exclude, linear-gradient(#000 0 0); }
@keyframes rlflow { to { background-position: -300% 0; } }
#rl .fill { background: rgba(8, 5, 14, .6); }
#rl .sh { text-shadow: 0 2px 6px rgba(0, 0, 0, .8); }
#rl .lobby { position: absolute; left: 50%; top: 110px; translate: -50% 0; display: flex; align-items: center; gap: 22px; width: max-content; max-width: 980px;
  padding: 16px 18px 16px 30px; border-radius: 30px; transition: opacity .4s, transform .5s cubic-bezier(.2, 1.3, .4, 1); }
#rl:not(.lobby):not(.failed) .lobby { opacity: 0; transform: scale(.9); }
#rl .lobby .txt { display: grid; gap: 2px; min-width: 0; }
#rl .t1 { font-weight: 800; font-size: 40px; line-height: 1.05; }
#rl .t2 { font-weight: 600; font-size: 25px; color: #f1e8ff; }
#rl .t2 b { font-weight: 800; color: var(--c3); }
#rl .prize { display: flex; align-items: center; gap: 8px; margin-top: 6px; font-weight: 700; font-size: 21px; color: #ffe08a; overflow-wrap: anywhere; }
#rl .prize svg { width: 22px; height: 22px; flex: none; fill: #ffd24a; }
#rl .prize:empty { display: none; }
#rl .timer { position: relative; flex: none; width: 108px; height: 108px; display: grid; place-items: center; }
#rl .timer svg { position: absolute; inset: 0; rotate: -90deg; }
#rl .timer circle { fill: none; stroke-width: 9; }
#rl .timer .bg { stroke: rgba(255, 255, 255, .14); }
#rl .timer .fg { stroke: var(--c2); stroke-linecap: round; stroke-dasharray: ${C}; transition: stroke-dashoffset .3s linear; }
#rl .timer span { font-weight: 800; font-size: 44px; }
#rl .timer.low span { color: #ff8fa3; }
#rl.failed .timer { display: none; }
#rl .joins { position: absolute; left: 0; right: 0; top: 270px; display: flex; justify-content: center; gap: 10px; height: 74px; transition: opacity .4s; }
#rl:not(.lobby) .joins { opacity: 0; }
#rl .joins .rltok { width: 64px; height: 64px; border-width: 4px; animation: rlpop .45s cubic-bezier(.2, 1.6, .4, 1) both; }
#rl .joins .more { align-self: center; font-weight: 800; font-size: 24px; padding: 0 6px; }
@keyframes rlpop { from { scale: 0; } }
#rl .reel { position: absolute; left: 0; right: 0; top: 145px; height: 230px; border-radius: 34px; opacity: 0; transition: opacity .4s; }
#rl.spin .reel, #rl.won .reel, #rl.done .reel { opacity: 1; }
#rl .window { position: absolute; inset: 0; overflow: hidden; border-radius: inherit;
  -webkit-mask: linear-gradient(90deg, transparent, #000 16% 84%, transparent); mask: linear-gradient(90deg, transparent, #000 16% 84%, transparent); }
#rl .rail { position: absolute; left: 0; top: 50%; translate: 0 -50%; display: flex; gap: 20px; will-change: transform; }
#rl .needle { position: absolute; left: 50%; top: 14px; bottom: 14px; width: 4px; translate: -50% 0; border-radius: 4px; background: #fff; z-index: 4;
  box-shadow: 0 0 14px var(--c1), 0 0 28px var(--c2); transition: opacity .4s; }
#rl .needle::before, #rl .needle::after { content: ""; position: absolute; left: 50%; translate: -50% 0; width: 22px; height: 12px; background: #fff; clip-path: polygon(0 0, 100% 0, 50% 100%); }
#rl .needle::before { top: -4px; } #rl .needle::after { bottom: -4px; rotate: 180deg; }
#rl.won .needle, #rl.done .needle { opacity: 0; }
#rl .goldtag { position: absolute; left: 50%; top: 100px; translate: -50% 0; padding: 6px 18px; border-radius: 99px; background: #ffd24a; color: #2a1600;
  font-weight: 800; font-size: 20px; letter-spacing: .06em; white-space: nowrap; opacity: 0; transition: opacity .4s; }
#rl.gold.spin .goldtag { opacity: 1; }
.rltok { position: relative; flex: none; width: ${TOKEN}px; height: ${TOKEN}px; border-radius: 50%; border: 5px solid var(--k, #fff); background: #111 center / cover;
  box-shadow: 0 0 16px color-mix(in srgb, var(--k, #fff) 45%, transparent); transition: scale .6s cubic-bezier(.2, 1.4, .3, 1), opacity .7s, box-shadow .6s; }
.rltok::after { content: ""; position: absolute; inset: 0 0 50% 0; border-radius: 50% 50% 0 0; background: linear-gradient(rgba(255,255,255,.35), transparent); }
.rltok i { position: absolute; right: -4px; bottom: -4px; width: 34%; height: 34%; border-radius: 50%; display: grid; place-items: center; border: 3px solid #0b0812; }
.rltok i svg { width: 58%; height: 58%; fill: #fff; }
.rltok i.tw { background: #9146ff; } .rltok i.tt { background: #111; }
#rl.won .rail .rltok:not(.win), #rl.done .rail .rltok:not(.win) { opacity: .12; scale: .85; }
.rltok.win { z-index: 5; scale: 1.55; box-shadow: 0 0 40px var(--k), 0 0 90px color-mix(in srgb, var(--k) 60%, transparent); }
.rltok .shine { position: absolute; inset: 0; border-radius: 50%; overflow: hidden; }
.rltok.win .shine::before { content: ""; position: absolute; top: 0; left: -150%; width: 70%; height: 100%; background: linear-gradient(90deg, transparent, rgba(255,255,255,.85), transparent);
  transform: skewX(-20deg); animation: rlsweep 1.2s ease-in-out .2s 3; }
@keyframes rlsweep { to { left: 170%; } }
#rl .card { position: absolute; left: 50%; top: 395px; translate: -50% 0; width: max-content; max-width: 980px; text-align: center; opacity: 0; transform: translateY(20px);
  transition: opacity .5s .3s, transform .6s .3s cubic-bezier(.2, 1.3, .4, 1); }
#rl.won .card, #rl.done .card { opacity: 1; transform: none; }
#rl .card .w1 { font-weight: 800; font-size: 30px; letter-spacing: .14em; color: #ffe08a; }
#rl .card .w2 { display: flex; align-items: center; justify-content: center; gap: 12px; font-weight: 800; font-size: 60px; line-height: 1.1; color: var(--k); overflow-wrap: anywhere; }
#rl .card .w2 .rltok { width: 40px; height: 40px; border: 0; box-shadow: none; background: none; }
#rl .card .w2 .rltok i { position: static; width: 40px; height: 40px; border: 0; }
#rl .card .w2 .rltok::after { display: none; }
#rl .card .from { font-weight: 600; font-size: 20px; color: #e9ddff; }
#rl .card .w3 { margin-top: 10px; display: inline-flex; align-items: center; gap: 12px; padding: 8px 20px; border-radius: 99px; font-weight: 700; font-size: 22px; }
#rl .card .w3 b { color: var(--c3); }
#rl .card .row { display: flex; justify-content: center; gap: 26px; margin-top: 10px; }
#rl .card .row div { display: grid; justify-items: center; gap: 6px; font-weight: 700; font-size: 22px; }
#rl .card .row .rltok { width: 92px; height: 92px; }
#rl.done.many .reel { opacity: 0; }
#rl.done.many .card { top: 110px; padding: 18px 30px 20px; border-radius: 30px; background: rgba(8, 5, 14, .6); }
#rl canvas { position: absolute; inset: -200px; width: calc(100% + 400px); height: calc(100% + 400px); }
#rltv { position: fixed; inset: 0; z-index: 60; display: grid; place-items: center; background: radial-gradient(60% 60% at 50% 45%, #241539, #07040c);
  font-family: "Poppins", "Outfit", sans-serif; color: #fff; opacity: 0; transition: opacity .5s; container-type: size; }
#rltv.on { opacity: 1; }
#rltv .card { display: grid; justify-items: center; gap: 2.2cqh; text-align: center; scale: .9; transition: scale .7s cubic-bezier(.2, 1.3, .4, 1); }
#rltv.on .card { scale: 1; }
#rltv .w1 { font-weight: 800; font-size: 17cqh; line-height: 1; letter-spacing: .08em; color: #ffe08a; text-shadow: 0 0 5cqh rgba(255, 200, 80, .55), 0 .8cqh 0 rgba(60, 25, 5, .7); }
#rltv .pic { width: 37cqh; height: 37cqh; border-radius: 50%; border: 1.4cqh solid var(--k); background: center / cover; box-shadow: 0 0 8cqh var(--k); }
#rltv .nm { font-weight: 800; font-size: 7.5cqh; line-height: 1; color: var(--k); text-shadow: 0 .4cqh 1.4cqh rgba(0, 0, 0, .7); max-width: 90cqw; overflow-wrap: anywhere; }
#rltv .cg { font-weight: 800; font-size: 12.5cqh; line-height: 1; text-shadow: 0 0 4cqh rgba(255, 255, 255, .35); }
#rltv .pz { font-weight: 700; font-size: 4cqh; color: #ffe08a; }
`;
    document.head.appendChild(s);
  }

  /* sounds, made here: a tick per picture, a chime on the win */
  let audio = null;
  function ac() { try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume && audio.resume(); } catch (e) {} return audio; }
  function tick(pitch) {
    const a = ac(); if (!a || a.state !== "running") return;
    const t = a.currentTime, o = a.createOscillator(), g = a.createGain();
    o.type = "triangle"; o.frequency.value = 1400 * pitch; g.gain.setValueAtTime(.09, t); g.gain.exponentialRampToValueAtTime(.0001, t + .05);
    o.connect(g).connect(a.destination); o.start(t); o.stop(t + .06);
  }
  function chime() {
    const a = ac(); if (!a || a.state !== "running") return;
    [523, 659, 784, 1047].forEach((f, i) => { const t = a.currentTime + i * .09, o = a.createOscillator(), g = a.createGain();
      o.type = "sine"; o.frequency.value = f; g.gain.setValueAtTime(.12, t); g.gain.exponentialRampToValueAtTime(.0001, t + .7); o.connect(g).connect(a.destination); o.start(t); o.stop(t + .75); });
  }

  let el = null, st = {}, spinId = "", wonId = "", raf = 0, muted = false, lite = false;
  const $ = s => el.querySelector(s);
  function mount(host, opts = {}) {
    css();
    muted = !!opts.muted; lite = !!opts.lite;
    el = document.createElement("div");
    el.id = "rl"; el.className = "off";
    el.innerHTML = `<div class="lobby ring fill sh"><div class="txt"><div class="t1">Roulette</div><div class="t2"></div><div class="prize"></div></div>
      <div class="timer"><svg viewBox="0 0 108 108" aria-hidden="true"><circle class="bg" cx="54" cy="54" r="46"/><circle class="fg" cx="54" cy="54" r="46"/></svg><span></span></div></div>
      <div class="joins"></div><div class="goldtag">BIG CROWD · BIG SPIN</div>
      <div class="reel ring fill"><div class="window"><div class="rail"></div></div><div class="needle"></div></div>
      <div class="card sh"></div><canvas></canvas>`;
    host.appendChild(el);
  }
  const tint = c => ["--c1", "--c2", "--c3"].forEach((k, i) => el.style.setProperty(k, c[i]));

  let clock = 0;
  function update(m) {
    if (!el) return;
    st = m; clock = performance.now();
    el.style.setProperty("--rls", m.scale || 1);
    const ph = m.phase;
    el.className = [ph === "idle" ? "off" : ph, m.big ? "gold" : "", (m.winners || []).length > 1 && ph === "done" ? "many" : ""].filter(Boolean).join(" ");
    if (ph === "lobby" || ph === "failed") lobby(m);
    if (ph === "spin" || ph === "won" || ph === "done") reel(m);
    if (ph === "won" || ph === "done") won(m);
    else { $(".card").innerHTML = ""; }
    if (ph === "lobby" || ph === "failed" || ph === "idle") { tint(SWEEP); spinId = ""; wonId = ""; }
    else if (ph === "spin") tint(m.big ? GOLD : SWEEP);
  }

  function lobby(m) {
    $(".t2").innerHTML = m.phase === "failed" ? esc(m.note) : `<b>${m.count}</b> joined · type <b>!join</b>`;
    $(".prize").innerHTML = m.prize ? GIFT + `<span>Prize: ${esc(m.prize)}${m.needed > 1 ? ` · ${m.needed} winners` : ""}</span>` : (m.needed > 1 ? GIFT + `<span>${m.needed} winners</span>` : "");
    const shown = m.joined || [];
    $(".joins").innerHTML = shown.map(p => tok(p)).join("") + (m.count > shown.length ? `<span class="more sh">+${m.count - shown.length}</span>` : "");
    countdown();
  }
  function countdown() {
    if (st.phase !== "lobby") return;
    const left = Math.max(0, st.left - (performance.now() - clock) / 1000), total = Math.max(st.total, st.left, 1);
    $(".timer span").textContent = Math.ceil(left);
    $(".timer .fg").style.strokeDashoffset = C * (1 - left / total);
    $(".timer").classList.toggle("low", left <= 5);
    if (left > 0) setTimeout(countdown, 250);
  }

  /* the reel: built once per spin, then moved by the time since it started */
  const ease = p => 1 - Math.pow(1 - p, 4.2);
  function reel(m) {
    const s = m.spin; if (!s) return;
    const id = s.nth + ":" + s.reel.map(p => p.name).join(",");
    const rail = $(".rail"), W = $(".window").offsetWidth || 980;
    const end = s.land * STEP + TOKEN / 2 - W / 2, over = end + s.jitter * STEP;
    if (id !== spinId) {
      spinId = id; wonId = "";
      rail.innerHTML = s.reel.map((p, i) => tok(p, i === s.land ? "landing" : "")).join("");
      cancelAnimationFrame(raf);
      const t0 = performance.now() - s.elapsed * 1000;
      let lastI = -1;
      const frame = now => {
        const t = (now - t0) / 1000;
        let x;
        if (t < s.seconds) x = over * ease(t / s.seconds);
        else { const u = Math.min(1, (t - s.seconds) / .6); x = over + (end - over) * (1 - Math.pow(1 - u, 3)); }
        rail.style.transform = `translateX(${-x}px)`;
        const i = Math.floor((x + W / 2) / STEP);
        if (i !== lastI && t < s.seconds) { lastI = i; if (st.sound && !muted) tick(m.big ? .55 + Math.random() * .05 : 1 + Math.random() * .08); }
        if (t < s.seconds + .6) raf = requestAnimationFrame(frame);
      };
      raf = requestAnimationFrame(frame);
    }
  }

  function won(m) {
    const all = m.winners || [], w = all[all.length - 1];
    if (!w) return;
    const id = w.nth + ":" + w.name;
    if (m.phase === "won" && id !== wonId) {
      wonId = id;
      cancelAnimationFrame(raf);
      const s = m.spin, W = $(".window").offsetWidth || 980;
      if (s) $(".rail").style.transform = `translateX(${-(s.land * STEP + TOKEN / 2 - W / 2)}px)`;
      $(".rail").querySelectorAll(".rltok").forEach(t => t.classList.remove("win"));
      const land = $(".rail .landing"); if (land) { land.classList.add("win"); land.style.setProperty("--k", color(w.color)); }
      if (st.sound && !muted) chime();
      sparks(color(w.color));
    }
    const k = color(w.color);
    tint([k, k, "#ffe08a"]);
    const claim = w.claimed ? "Claimed" : w.claim_left != null ? `type <b>!claim</b> ${Math.ceil(w.claim_left)}` : "";
    const line = [m.prize ? esc(m.prize) : "", claim].filter(Boolean).join(" · ");
    if (m.phase === "done" && all.length > 1) {
      $(".card").innerHTML = `<div class="w1">${all.length} WINNERS</div><div class="row">${all.map(p => `<div style="color:${color(p.color)}">${tok(p)}${esc(p.name)}</div>`).join("")}</div>`
        + (m.prize ? `<div class="w3 ring fill">${esc(m.prize)}</div>` : "");
    } else {
      $(".card").style.setProperty("--k", k);
      $(".card").innerHTML = `<div class="w1">${m.needed > 1 ? `WINNER ${w.nth} OF ${m.needed}` : "WINNER"}</div>
        <div class="w2"><span class="rltok">${mark(w)}</span>${esc(w.name)}</div>${w.from ? `<div class="from">from ${esc(w.from)}'s chat</div>` : ""}
        ${line ? `<div class="w3 ring fill">${line}</div>` : ""}`;
    }
  }

  function sparks(k) {
    if (lite || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const c = $("canvas"), x = c.getContext("2d"), W = c.width = c.offsetWidth, H = c.height = c.offsetHeight, cx = W / 2, cy = H / 2 + 0;
    const ps = Array.from({ length: 90 }, () => { const a = Math.random() * Math.PI * 2, v = 4 + Math.random() * 9;
      return { x: cx, y: cy, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 3, l: 1, c: Math.random() < .35 ? "#fff" : Math.random() < .5 ? "#ffe08a" : k }; });
    const step = () => {
      x.clearRect(0, 0, W, H);
      let alive = 0;
      for (const p of ps) { if (p.l <= 0) continue; alive++; p.x += p.vx; p.y += p.vy; p.vy += .22; p.vx *= .985; p.l -= .014;
        x.globalAlpha = Math.max(0, p.l); x.fillStyle = p.c; x.beginPath(); x.arc(p.x, p.y, 3.2, 0, 7); x.fill(); }
      x.globalAlpha = 1;
      if (alive) requestAnimationFrame(step);
    };
    step();
  }

  // the claim countdown ticks between the server's updates
  setInterval(() => {
    if (!el || (st.phase !== "won" && st.phase !== "done")) return;
    const gone = (performance.now() - clock) / 1000;
    won({ ...st, winners: (st.winners || []).map(w => w.claim_left == null ? w : { ...w, claim_left: Math.max(0, w.claim_left - gone) }) });
  }, 1000);

  /* the TV: only the winner */
  let tvEl = null;
  function tv(host, ev) {
    css();
    if (!tvEl) { tvEl = document.createElement("div"); tvEl.id = "rltv"; host.appendChild(tvEl); }
    const w = ev.winner, k = color(w.color);
    tvEl.innerHTML = `<div class="card"><div class="w1">WINNER</div><div class="pic" style="--k:${k};background-image:url('${esc(pic(w))}')"></div>
      <div class="nm" style="--k:${k}">${esc(w.name)}</div><div class="cg">Congrats!</div>${ev.prize ? `<div class="pz">${esc(ev.prize)}</div>` : ""}</div>`;
    requestAnimationFrame(() => tvEl.classList.add("on"));
  }
  function tvHide() { if (tvEl) tvEl.classList.remove("on"); }

  return { mount, update, tv, tvHide };
})();
