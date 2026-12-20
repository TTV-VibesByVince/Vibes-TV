/* Moments (3.0): short videos over the stream, for TikTok likes (and later gifts).

   Moments.video(host, { src, key, volume, muted, onDone })
     plays a video in host. key: true takes out a green screen as it plays
     (WebGL; a slower canvas fallback without it), so a video straight from a
     green-screen pack works with no editing. Returns { el, stop }.
   Moments.like(host, ev, { muted, lite })
     a like moment: ev = { video: {src, seconds, volume}, key, place: left|center|right,
     name: show their name?, person: {name, avatar, likes}, reveal, hold }. With reveal
     (seconds into the video), their name comes in then and fades with the end of the
     video, or after hold seconds; without it, it's up for the whole video.
   Moments.gift(host, ev, { muted, lite })
     a gift effect: ev = { fx: hearts|confetti|rain|video, gift: {name, image}, count,
     and for a video: video, key, place }. Bursts play at once (a few at most);
     videos come one at a time from the server.
   Moments.streak(host, ev)
     a combo's live counter: ev = { key, done, place: left|right, person: {name, avatar},
     gift: {name, image}, count, coins }. One pill per key, stacked on that side.
   Moments.viewer(host, ev)
     a small card in a corner: ev = { card: back|share|streak|watch, place, seconds,
     person, title, line, goal?: {n, at, text}, need?: {part, done, text}, visits, streak }.
   Moments.welcome(host, ev, { lite })
     a big one in the middle: ev = { card: new|away, seconds, title, line, person }.
   Moments.goal(host, ev, { lite })
     a like or share goal reached: ev = { kind, at, text, seconds, next: {at, text} }.
   These three take ev.color, the card's colour (without it, one per kind of card).
   For the last two, opts.burst is where their confetti falls, if not in host. */
(function () {
  "use strict";
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  /* How green a pixel is: g minus the bigger of r and b. Clear green is ~0.5+,
     skin, yellow, blue and purple are below 0. Between EDGE_LO and EDGE_HI the
     pixel is see-through in part (soft edges), and green spill is taken off. */
  const EDGE_LO = 0.08, EDGE_HI = 0.22;

  const FRAG = `precision mediump float;
uniform sampler2D t; varying vec2 v;
void main() {
  vec4 c = texture2D(t, v);
  float m = max(c.r, c.b);
  float g = c.g - m;
  float a = 1.0 - smoothstep(${EDGE_LO.toFixed(2)}, ${EDGE_HI.toFixed(2)}, g);
  vec3 col = vec3(c.r, min(c.g, m + 0.02), c.b);
  gl_FragColor = vec4(col * a, a);
}`;
  const VERT = `attribute vec2 p; varying vec2 v;
void main() { v = vec2((p.x + 1.0) / 2.0, (1.0 - p.y) / 2.0); gl_Position = vec4(p, 0.0, 1.0); }`;

  function glKeyer(canvas) {
    const gl = canvas.getContext("webgl", { premultipliedAlpha: true, alpha: true });
    if (!gl) return null;
    const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return null;
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    for (const [k, val] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
                            [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, k, val);
    return video => {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
  }

  function cpuKeyer(canvas) {               // no WebGL: the same maths, at half size
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    return video => {
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const img = ctx.getImageData(0, 0, canvas.width, canvas.height), d = img.data;
      for (let i = 0; i < d.length; i += 4) {
        const r = d[i] / 255, g = d[i + 1] / 255, b = d[i + 2] / 255, m = Math.max(r, b), x = g - m;
        const s = Math.min(1, Math.max(0, (x - EDGE_LO) / (EDGE_HI - EDGE_LO))), a = 1 - s * s * (3 - 2 * s);
        d[i + 1] = Math.min(d[i + 1], (m + 0.02) * 255);
        d[i + 3] = a * 255;
      }
      ctx.putImageData(img, 0, 0);
    };
  }

  function video(host, o) {
    const el = document.createElement("div");
    el.className = "mo-video";
    const v = document.createElement("video");
    v.src = o.src; v.playsInline = true; v.preload = "auto"; v.crossOrigin = "anonymous";
    v.muted = !!o.muted; v.volume = Math.max(0, Math.min(1, o.volume ?? 0.6));
    let canvas = null, draw = null, raf = 0, done = false;
    if (o.key) {
      canvas = document.createElement("canvas");
      el.appendChild(canvas);
      v.style.display = "none";
    }
    el.appendChild(v);
    host.appendChild(el);
    const frame = () => {
      if (done) return;
      if (v.readyState >= 2 && draw) draw(v);
      raf = v.requestVideoFrameCallback ? v.requestVideoFrameCallback(frame) : requestAnimationFrame(frame);
    };
    v.addEventListener("loadedmetadata", () => {
      if (!canvas) return;
      const w = v.videoWidth || 1080, h = v.videoHeight || 1920;
      canvas.width = w; canvas.height = h;
      draw = glKeyer(canvas);
      if (!draw) {
        const small = document.createElement("canvas");
        small.width = Math.round(w / 2); small.height = Math.round(h / 2);
        el.replaceChild(small, canvas);
        canvas = small;
        draw = cpuKeyer(canvas);
      }
      frame();
    });
    const stop = () => {
      if (done) return;
      done = true;
      if (v.cancelVideoFrameCallback && raf) v.cancelVideoFrameCallback(raf); else cancelAnimationFrame(raf);
      v.pause(); v.removeAttribute("src"); v.load();
      el.remove();
      if (o.onDone) o.onDone();
    };
    v.addEventListener("ended", stop);
    v.addEventListener("error", stop);
    v.play().catch(() => { v.muted = true; v.play().catch(stop); });     // a page that may not play sound still plays it
    return { el, video: v, stop };
  }

  function css() {
    if (document.getElementById("mo-css")) return;
    const st = document.createElement("style");
    st.id = "mo-css";
    st.textContent = `
.mo-like { position: absolute; inset: 0; z-index: 35; display: flex; pointer-events: none; container-type: size; }
.mo-like.left { justify-content: flex-start; } .mo-like.center { justify-content: center; } .mo-like.right { justify-content: flex-end; }
.mo-col { position: relative; height: 100%; }
.mo-video { height: 100%; }
.mo-video canvas, .mo-video video { display: block; height: 100cqh; max-width: 100cqw; width: auto; }
.mo-card { position: absolute; left: 50%; bottom: 9cqh; transform: translate(-50%, 2cqh) scale(.9); opacity: 0;
  display: flex; align-items: center; gap: 1.4cqh; padding: 1.1cqh 2.4cqh 1.1cqh 1.1cqh; border-radius: 99px; white-space: nowrap;
  background: rgba(14, 8, 22, .82); border: .25cqh solid #fe2c55; box-shadow: 0 1cqh 3cqh rgba(0, 0, 0, .45);
  font-family: Poppins, "Outfit", system-ui, sans-serif; color: #fff; transition: opacity .45s, transform .6s cubic-bezier(.2, 1.5, .3, 1); }
.mo-like.on .mo-card { opacity: 1; transform: translate(-50%, 0) scale(1); }
.mo-like.out .mo-card { opacity: 0; transform: translate(-50%, -1cqh) scale(.96); transition: opacity .6s, transform .6s; }
.mo-pic { width: 6.4cqh; height: 6.4cqh; border-radius: 50%; object-fit: cover; flex: none; border: .25cqh solid #fff;
  display: grid; place-items: center; font-weight: 800; font-size: 3cqh; background: #fe2c55; }
.mo-name { font-weight: 800; font-size: 3.1cqh; line-height: 1.05; }
.mo-count { font-weight: 700; font-size: 2.3cqh; color: #ff9fb4; display: flex; align-items: center; gap: .6cqh; }
.mo-count svg { width: 2.4cqh; height: 2.4cqh; fill: #fe2c55; }
.mo-streaks { position: absolute; top: 24vh; z-index: 36; display: flex; flex-direction: column; gap: 1.2vh; pointer-events: none; container-type: normal; }
.mo-streaks.left { left: 2.5vh; align-items: flex-start; } .mo-streaks.right { right: 2.5vh; align-items: flex-end; }
.mo-streak { display: flex; align-items: center; gap: 1.1vh; padding: .8vh 2.2vh .8vh .8vh; border-radius: 99px; white-space: nowrap;
  background: rgba(14, 8, 22, .84); border: .22vh solid rgba(254, 44, 85, .85); box-shadow: 0 .8vh 2.4vh rgba(0, 0, 0, .45);
  font-family: Poppins, "Outfit", system-ui, sans-serif; color: #fff; opacity: 0; transform: translateX(var(--from)) scale(.92);
  transition: opacity .35s, transform .5s cubic-bezier(.2, 1.5, .3, 1), border-color .3s, box-shadow .3s; }
.mo-streaks.left .mo-streak { --from: -4vh; } .mo-streaks.right .mo-streak { --from: 4vh; flex-direction: row-reverse; padding: .8vh .8vh .8vh 2.2vh; }
.mo-streak.on { opacity: 1; transform: none; }
.mo-streak.out { opacity: 0; transform: translateY(-1.5vh) scale(.96); transition: opacity .6s, transform .6s; }
.mo-streak .mo-pic { width: 5.4vh; height: 5.4vh; border-width: .22vh; font-size: 2.4vh; }
.mo-streak .mo-gift { width: 5vh; height: 5vh; object-fit: contain; flex: none; filter: drop-shadow(0 .4vh .8vh rgba(0, 0, 0, .5)); }
.mo-streak .mo-who { display: flex; flex-direction: column; line-height: 1.05; }
.mo-streaks.right .mo-who { align-items: flex-end; }
.mo-streak .mo-sname { font-weight: 800; font-size: 2.2vh; max-width: 26vh; overflow: hidden; text-overflow: ellipsis; }
.mo-streak .mo-sgift { font-weight: 600; font-size: 1.7vh; color: #ff9fb4; }
.mo-streak .mo-x { font-weight: 900; font-size: 4.6vh; line-height: 1; font-variant-numeric: tabular-nums; color: #fff;
  text-shadow: 0 0 1.6vh rgba(254, 44, 85, .8), .25vh .25vh 0 #fe2c55, -.25vh -.25vh 0 #25f4ee; display: inline-block; }
.mo-streak .mo-x small { font-size: .55em; margin-right: .1em; opacity: .85; }
.mo-streak .mo-x.bump { animation: mo-bump .28s cubic-bezier(.2, 1.6, .4, 1); }
.mo-streak.done { border-color: #ffc34d; box-shadow: 0 0 3vh rgba(255, 195, 77, .55), 0 .8vh 2.4vh rgba(0, 0, 0, .45); }
.mo-streak.done .mo-x { animation: mo-bump .5s cubic-bezier(.2, 1.6, .4, 1); text-shadow: 0 0 2vh rgba(255, 195, 77, .9), .25vh .25vh 0 #fe2c55, -.25vh -.25vh 0 #25f4ee; }
.mo-vcard { position: absolute; z-index: 37; display: flex; align-items: center; gap: 1.6vh; padding: 1.3vh 2.4vh 1.3vh 1.3vh; border-radius: 2.4vh; pointer-events: none;
  min-width: 36vh; max-width: 62vh; background: rgba(14, 8, 22, .88); border: .22vh solid rgba(255, 255, 255, .16); box-shadow: 0 1vh 3vh rgba(0, 0, 0, .45);
  font-family: "Outfit", system-ui, sans-serif; color: #fff; opacity: 0; transform: translateY(var(--from)); transition: opacity .35s, transform .5s cubic-bezier(.2, 1, .3, 1); }
.mo-vcard.on { opacity: 1; transform: none; }
.mo-vcard.out { opacity: 0; transition: opacity .5s, transform .5s; }
.mo-vcard[data-place^="top"] { top: 3vh; --from: -3vh; } .mo-vcard[data-place^="bottom"] { bottom: 3vh; --from: 3vh; }
.mo-vcard[data-place$="left"] { left: 3vh; } .mo-vcard[data-place$="right"] { right: 3vh; } .mo-vcard[data-place$="center"] { left: 0; right: 0; margin: 0 auto; width: fit-content; }
.mo-vcard .mo-pic { width: 7.6vh; height: 7.6vh; font-size: 3.4vh; border-width: .3vh; background: #9146ff; }
.mo-vcard .mo-vtext { min-width: 0; flex: 1; }
.mo-vcard .mo-vtitle { font-weight: 800; font-size: 2.7vh; line-height: 1.15; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mo-vcard .mo-vline { font-weight: 600; font-size: 2.1vh; line-height: 1.3; color: #cfc6e2; }
.mo-vcard .mo-vsmall { font-weight: 500; font-size: 1.75vh; line-height: 1.35; color: #a99fc0; }
.mo-vcard .mo-vbar { height: 1vh; border-radius: 99px; background: rgba(255, 255, 255, .14); overflow: hidden; margin: .7vh 0 .5vh; }
.mo-vcard .mo-vbar i { display: block; height: 100%; width: 0; border-radius: 99px; background: #9146ff; transition: width .9s cubic-bezier(.2, 1, .3, 1) .35s; }
.mo-vcard[data-card="share"] .mo-pic { background: #0d8f88; } .mo-vcard[data-card="share"] .mo-vbar i { background: #25f4ee; }
.mo-vcard[data-card="streak"] { border-color: #ff8a3d; } .mo-vcard[data-card="streak"] .mo-pic { background: #c9541a; } .mo-vcard[data-card="streak"] .mo-vline { color: #ffb88a; font-size: 2.4vh; font-weight: 800; }
.mo-vcard[data-card="watch"] .mo-vline { color: #fff; font-size: 2.9vh; font-weight: 800; }
.mo-vcard .done { color: #3ddc84; } .mo-vcard .mo-vbar.done i { background: #3ddc84; }
.mo-flame { width: 8.4vh; height: 8.4vh; flex: none; position: relative; display: grid; place-items: center; }
.mo-flame svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; filter: drop-shadow(0 0 1vh rgba(255, 120, 30, .75)); }
.mo-flame path { transform-box: view-box; transform-origin: 12px 22px; }
.mo-flame .f1 { animation: mo-lick1 .62s ease-in-out infinite alternate; } .mo-flame .f2 { animation: mo-lick2 .47s ease-in-out infinite alternate; } .mo-flame .f3 { animation: mo-lick3 .38s ease-in-out infinite alternate; }
.mo-flame i { position: absolute; left: 50%; bottom: 45%; width: .7vh; height: .7vh; border-radius: 50%; background: #ffc34d; opacity: 0; animation: mo-spark 1.3s linear infinite; }
.mo-flame i:nth-of-type(1) { --x: -2.6vh; } .mo-flame i:nth-of-type(2) { --x: 2.2vh; animation-delay: .28s; } .mo-flame i:nth-of-type(3) { --x: -1vh; animation-delay: .55s; background: #ff8a3d; }
.mo-flame i:nth-of-type(4) { --x: 3vh; animation-delay: .8s; background: #ff8a3d; } .mo-flame i:nth-of-type(5) { --x: .8vh; animation-delay: 1.05s; }
.mo-flame b { position: relative; font-weight: 900; font-size: 2.7vh; padding-top: 2.6vh; color: #3a1200; font-variant-numeric: tabular-nums; }
.mo-flame b.long { font-size: 2vh; padding-top: 3vh; }
@keyframes mo-lick1 { from { transform: scale(1, .94) skewX(-4deg); } to { transform: scale(1.06, 1.1) skewX(5deg); } }
@keyframes mo-lick2 { from { transform: scale(.74, .74) skewX(5deg); } to { transform: scale(.8, .9) skewX(-5deg); } }
@keyframes mo-lick3 { from { transform: scale(.52, .5) skewX(-4deg); } to { transform: scale(.58, .62) skewX(6deg); } }
@keyframes mo-spark { 0% { opacity: 0; transform: translate(-50%, 0) scale(1); } 15% { opacity: 1; } 100% { opacity: 0; transform: translate(calc(-50% + var(--x)), -7vh) scale(.3); } }
.mo-hi { position: absolute; inset: 0; z-index: 36; display: grid; place-items: center; pointer-events: none; opacity: 0; transition: opacity .4s;
  font-family: "Outfit", system-ui, sans-serif; color: #fff; text-align: center; }
.mo-hi.on { opacity: 1; } .mo-hi.out { opacity: 0; transition: opacity .6s; }
.mo-hibox { display: flex; flex-direction: column; align-items: center; padding: 3.4vh 7vh 3.8vh; border-radius: 4vh; background: rgba(14, 8, 22, .88); border: .3vh solid var(--c);
  box-shadow: 0 2vh 6vh rgba(0, 0, 0, .5); transform: scale(.86); transition: transform .6s cubic-bezier(.2, 1.4, .4, 1); max-width: 80vw; }
.mo-hi.on .mo-hibox { transform: none; }
.mo-hi .mo-pic { width: 20vh; height: 20vh; font-size: 9vh; border: .7vh solid var(--c); background: #2a1c44; }
.mo-hipic { position: relative; margin-bottom: 1.8vh; }
.mo-wave { position: absolute; right: -3.2vh; bottom: -1vh; font-size: 7.4vh; line-height: 1; transform-origin: 70% 80%; animation: mo-wave 1.1s ease-in-out .5s 3; }
.mo-hititle { font-weight: 900; font-size: 7vh; line-height: 1.02; color: var(--c); }
.mo-hiname { font-weight: 800; font-size: 5vh; line-height: 1.15; max-width: 70vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mo-hiline { font-weight: 600; font-size: 3.2vh; color: #d9d0ea; margin-top: .6vh; }
.mo-hinext { font-weight: 600; font-size: 2.5vh; color: #b5abc9; margin-top: 1.6vh; }
.mo-vcard.tint { border: .3vh solid var(--c); background: color-mix(in srgb, var(--c) 20%, rgba(14, 8, 22, .92)); box-shadow: 0 0 2.6vh color-mix(in srgb, var(--c) 40%, transparent), 0 1vh 3vh rgba(0, 0, 0, .45); }
.mo-vcard.tint .mo-pic { background: color-mix(in srgb, var(--c) 50%, #160c22); border-color: var(--c); }
.mo-vcard.tint:not([data-card="watch"]) .mo-vline { color: color-mix(in srgb, var(--c) 72%, #fff); }
.mo-vcard.tint .mo-vsmall:not(.done) { color: color-mix(in srgb, var(--c) 25%, #d9d0ea); }
.mo-vcard.tint .mo-vbar:not(.done) i { background: var(--c); }
.mo-hi.tint .mo-hibox { background: color-mix(in srgb, var(--c) 20%, rgba(14, 8, 22, .92)); box-shadow: 0 0 5vh color-mix(in srgb, var(--c) 40%, transparent), 0 2vh 6vh rgba(0, 0, 0, .5); }
.mo-hi.tint .mo-pic { background: color-mix(in srgb, var(--c) 35%, #160c22); }
@keyframes mo-wave { 0%, 100% { transform: rotate(0); } 25% { transform: rotate(20deg); } 75% { transform: rotate(-12deg); } }
@keyframes mo-bump { 0% { transform: scale(1); } 40% { transform: scale(1.35); } 100% { transform: scale(1); } }`;
    document.head.appendChild(st);
  }

  const HEART = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.1C.9 8.6 3 5 6.5 5c2 0 3.6 1.1 4.5 2.6C11.9 6.1 13.5 5 15.5 5 19 5 21.1 8.6 19.6 11.9 17.5 16.4 12 21 12 21z"/></svg>';

  function column(host, ev, opts) {          // a video at full height: left, middle or right
    css();
    const box = document.createElement("div");
    box.className = "mo-like " + (["left", "center", "right"].includes(ev.place) ? ev.place : "center");
    const col = document.createElement("div");
    col.className = "mo-col";
    box.appendChild(col);
    host.appendChild(box);
    let stopped = false, timer = 0;
    const end = () => { if (stopped) return; stopped = true; clearTimeout(timer); box.remove(); if (opts.onDone) opts.onDone(); };
    const player = video(col, { src: ev.video.src, key: !!ev.key, volume: ev.video.volume, muted: opts.muted, onDone: end });
    timer = setTimeout(player.stop, (((ev.video && ev.video.seconds) || 8) + 1.5) * 1000);     // never stuck on screen
    return { box, col, stop: player.stop };
  }

  /* ── bursts: hearts float up, confetti falls, or the gift's own picture rains down ── */
  let bursts = 0;
  const MAX_BURSTS = 4;                     // a flood of small gifts can't bog the overlay down
  const PALETTE = ["#fe2c55", "#25f4ee", "#ffc34d", "#b483ff", "#3ddc84", "#ff8a3d", "#ffffff"];
  const HEART_PATH = new Path2D("M12 21s-7.5-4.6-9.6-9.1C.9 8.6 3 5 6.5 5c2 0 3.6 1.1 4.5 2.6C11.9 6.1 13.5 5 15.5 5 19 5 21.1 8.6 19.6 11.9 17.5 16.4 12 21 12 21z");

  function burst(host, ev, opts) {
    if (bursts >= MAX_BURSTS) return null;
    bursts++;
    const c = document.createElement("canvas");
    c.className = "mo-burst";
    c.style.cssText = "position:absolute;inset:0;width:100%;height:100%;z-index:34;pointer-events:none";
    host.appendChild(c);
    const W = c.width = host.clientWidth || innerWidth, H = c.height = host.clientHeight || innerHeight;
    const ctx = c.getContext("2d"), lite = opts.lite ? 0.5 : 1, r = Math.random, fx = ev.fx;
    const count = Math.max(1, Math.min(50, ev.count || 1));
    let pic = null;
    if (fx === "rain" && ev.gift && ev.gift.image) { pic = new Image(); pic.src = ev.gift.image; }
    const n = Math.round(lite * (fx === "hearts" ? 14 + count * 2 : fx === "confetti" ? 140 : 26 + count));
    const parts = Array.from({ length: n }, (_, i) => fx === "hearts"
      ? { x: W * (0.04 + r() * 0.16) + (i % 2 ? W * 0.76 : 0), y: H + r() * H * 0.4, vx: (r() - 0.5) * 30, vy: -(120 + r() * 160),
          s: 18 + r() * 26, c: PALETTE[i % 3], w: r() * 6.28, delay: r() * 1.6 }
      : fx === "confetti"
      ? { x: W * (0.2 + r() * 0.6), y: H * 0.35, vx: (r() - 0.5) * 900, vy: -(250 + r() * 650), s: 8 + r() * 10, c: PALETTE[i % PALETTE.length],
          a: r() * 6.28, va: (r() - 0.5) * 12, delay: r() * 0.15 }
      : { x: r() * W, y: -80 - r() * H * 0.9, vx: (r() - 0.5) * 40, vy: 220 + r() * 260, s: 44 + r() * 46, a: (r() - 0.5) * 0.8, va: (r() - 0.5) * 2, delay: 0 });
    const LIFE = fx === "hearts" ? 4.6 : 4.2;
    let t0 = 0, last = 0;
    const frame = now => {
      if (!t0) t0 = last = now;
      const t = (now - t0) / 1000, dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      ctx.clearRect(0, 0, W, H);
      const fade = Math.min(1, Math.max(0, (LIFE - t) / 0.8));
      for (const p of parts) {
        if (t < p.delay) continue;
        if (fx === "confetti") { p.vy += 900 * dt; p.vx *= 0.985; p.a += p.va * dt; }
        else if (fx === "hearts") { p.w += dt * 2.4; p.vx = Math.sin(p.w) * 40; }
        else { p.a += p.va * dt; }
        p.x += p.vx * dt; p.y += p.vy * dt;
        ctx.save();
        ctx.globalAlpha = fade;
        ctx.translate(p.x, p.y);
        if (fx === "hearts") {
          ctx.scale(p.s / 24, p.s / 24); ctx.translate(-12, -12);
          ctx.fillStyle = p.c; ctx.fill(HEART_PATH);
        } else if (fx === "confetti") {
          ctx.rotate(p.a); ctx.fillStyle = p.c; ctx.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2);
        } else if (pic && pic.complete && pic.naturalWidth) {
          ctx.rotate(p.a); ctx.drawImage(pic, -p.s / 2, -p.s / 2, p.s, p.s);
        } else {
          ctx.rotate(p.a); ctx.scale(p.s / 40, p.s / 40); ctx.translate(-12, -12); ctx.fillStyle = "#fe2c55"; ctx.fill(HEART_PATH);
        }
        ctx.restore();
      }
      if (t < LIFE) requestAnimationFrame(frame);
      else { c.remove(); bursts--; }
    };
    requestAnimationFrame(frame);
    return c;
  }

  function gift(host, ev, opts) {
    opts = opts || {};
    if (ev.fx === "video" && ev.video) return column(host, ev, opts);
    if (["hearts", "confetti", "rain"].includes(ev.fx)) return burst(host, ev, opts);
    return null;
  }

  /* ── combo counters: a pill per person and gift, ×count going up as they tap ── */
  const STREAK_MAX = 4;                       // pills on screen at once (the oldest gives way)
  const STREAK_IDLE = 6000;                   // ms: a combo that went quiet (its end got lost) fades
  const STREAK_LINGER = 2600;                 // ms: the final count stays up this long
  const streaks = new Map();                  // key -> {el, count, timer}

  function streakBox(host, place) {
    const side = place === "right" ? "right" : "left";
    let box = host.querySelector(".mo-streaks." + side);
    if (!box) { box = document.createElement("div"); box.className = "mo-streaks " + side; host.appendChild(box); }
    return box;
  }

  function dropStreak(key) {
    const s = streaks.get(key);
    if (!s) return;
    streaks.delete(key);
    clearTimeout(s.timer);
    s.el.classList.add("out");
    setTimeout(() => s.el.remove(), 650);
  }

  function streak(host, ev) {
    css();
    let s = streaks.get(ev.key);
    if (!s) {
      if (ev.done) return null;                 // a combo that ended before we saw it start
      if (streaks.size >= STREAK_MAX) dropStreak(streaks.keys().next().value);
      const p = ev.person || {}, g = ev.gift || {};
      const el = document.createElement("div");
      el.className = "mo-streak";
      const initial = esc((p.name || "?").slice(0, 1).toUpperCase());
      el.innerHTML = (p.avatar ? `<img class="mo-pic" src="${esc(p.avatar)}" alt="">` : `<span class="mo-pic">${initial}</span>`)
        + `<span class="mo-who"><span class="mo-sname">${esc(p.name || "Someone")}</span><span class="mo-sgift">${esc(g.name || "Gift")}</span></span>`
        + (g.image ? `<img class="mo-gift" src="${esc(g.image)}" alt="">` : "")
        + `<span class="mo-x"><small>×</small><b>0</b></span>`;
      const pic = el.querySelector("img.mo-pic");
      if (pic) pic.onerror = () => { pic.outerHTML = `<span class="mo-pic">${initial}</span>`; };
      const gi = el.querySelector(".mo-gift");
      if (gi) gi.onerror = () => gi.remove();
      streakBox(host, ev.place).appendChild(el);
      requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add("on")));
      s = { el, count: 0, timer: 0 };
      streaks.set(ev.key, s);
    }
    if (ev.count > s.count) {                   // taps can arrive out of order: the count never goes back
      s.count = ev.count;
      s.el.querySelector(".mo-x b").textContent = ev.count.toLocaleString();
      const x = s.el.querySelector(".mo-x");
      x.classList.remove("bump"); void x.offsetWidth; x.classList.add("bump");
    }
    clearTimeout(s.timer);
    if (ev.done) {
      s.el.classList.add("done");
      s.timer = setTimeout(() => dropStreak(ev.key), STREAK_LINGER);
    } else s.timer = setTimeout(() => dropStreak(ev.key), STREAK_IDLE);
    return s.el;
  }

  function like(host, ev, opts) {
    opts = opts || {};
    css();
    const box = document.createElement("div");
    box.className = "mo-like " + (["left", "center", "right"].includes(ev.place) ? ev.place : "center");
    const col = document.createElement("div");
    col.className = "mo-col";
    box.appendChild(col);
    host.appendChild(box);
    const p = ev.person || {}, secs = (ev.video && ev.video.seconds) || 8;
    let card = null;
    if (ev.name !== false) {
      card = document.createElement("div");
      card.className = "mo-card";
      const pic = p.avatar ? `<img class="mo-pic" src="${esc(p.avatar)}" alt="">` : `<span class="mo-pic">${esc((p.name || "?").slice(0, 1).toUpperCase())}</span>`;
      card.innerHTML = `${pic}<div><div class="mo-name">${esc(p.name)}</div><div class="mo-count">${HEART}${esc(Number(p.likes || 0).toLocaleString())} likes!</div></div>`;
      const img = card.querySelector("img");
      if (img) img.onerror = () => { img.outerHTML = `<span class="mo-pic">${esc((p.name || "?").slice(0, 1).toUpperCase())}</span>`; };
    }
    const timers = [], reveal = ev.reveal > 0 ? ev.reveal : 0, hold = ev.hold > 0 ? ev.hold : 0;
    const cardIn = reveal ? reveal * 1000 : 500;
    const cardOut = reveal && hold ? (reveal + hold) * 1000                       // a set time
      : Math.max(cardIn + 1000, (secs - 0.7) * 1000);                         // fades with the end of the video
    let videoOver = false, cardOver = !card, gone = false;
    const end = () => {                       // when the video and their name are both done
      if (gone || !(videoOver && cardOver)) return;
      gone = true; timers.forEach(clearTimeout); box.remove(); if (opts.onDone) opts.onDone();
    };
    const player = video(col, { src: ev.video.src, key: !!ev.key, volume: ev.video.volume, muted: opts.muted, onDone: () => { videoOver = true; end(); } });
    if (card) {
      col.appendChild(card);
      timers.push(setTimeout(() => box.classList.add("on"), cardIn));
      timers.push(setTimeout(() => box.classList.add("out"), cardOut));
      timers.push(setTimeout(() => { cardOver = true; end(); }, cardOut + 700));
    }
    timers.push(setTimeout(() => { player.stop(); videoOver = cardOver = true; end(); }, (Math.max(secs, (cardOut + 700) / 1000) + 1.5) * 1000));     // never stuck on screen
    return { el: box, stop: player.stop };
  }

  /* ── viewers (3.1): small corner cards, big welcomes, and goals reached ── */
  const initialOf = p => esc((p.name || "?").slice(0, 1).toUpperCase());
  const picOf = p => p.avatar ? `<img class="mo-pic" src="${esc(p.avatar)}" alt="">` : `<span class="mo-pic">${initialOf(p)}</span>`;
  function fixPic(el, p) {
    const img = el.querySelector("img.mo-pic");
    if (img) img.onerror = () => { img.outerHTML = `<span class="mo-pic">${initialOf(p)}</span>`; };
  }
  /* a little fire: three flames licking at their own pace, and sparks going up */
  const TONGUE = "M12.600 1.500c.8 3.600-1 5.300-2.800 7.300C8 10.700 5.500 12.600 5.500 16a6.500 6.500 0 0 0 13 0c0-2.900-1.400-4.800-2.500-6.400-.3 1.500-1 2.500-2 3 .5-4-.2-8.300-1.400-11.100z".replace(/(\.\d)0+/g, "$1");
  const FLAME = `<svg viewBox="0 0 24 24" aria-hidden="true"><path class="f1" fill="#ff4d1f" d="${TONGUE}"/><path class="f2" fill="#ff9a2e" d="${TONGUE}"/><path class="f3" fill="#ffd95e" d="${TONGUE}"/></svg>`
    + "<i></i>".repeat(5);

  function show(host, el, seconds) {
    host.appendChild(el);
    requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add("on")));
    setTimeout(() => { el.classList.add("on"); el.classList.add("out"); }, Math.max(1, seconds - 0.5) * 1000);
    setTimeout(() => el.remove(), (seconds + 0.2) * 1000);
    return el;
  }

  function tint(el, color) {
    if (!/^#[0-9a-f]{6}$/i.test(color || "")) return;
    el.classList.add("tint");
    el.style.setProperty("--c", color);
  }

  function viewer(host, ev) {
    css();
    const p = ev.person || {}, el = document.createElement("div");
    el.className = "mo-vcard";
    tint(el, ev.color);
    el.dataset.card = ev.card; el.dataset.place = ev.place || "bottom-right";
    const fire = ev.card === "watch" ? ev.streak : ev.count;        // their streak, shown in the fire
    let more = "";
    if (ev.card === "share" && ev.goal) {
      more = `<div class="mo-vbar"><i data-w="${Math.min(100, ev.goal.n / ev.goal.at * 100)}"></i></div>`
        + `<div class="mo-vsmall">${ev.goal.n.toLocaleString()} of ${ev.goal.at.toLocaleString()} shares${ev.goal.text ? ": " + esc(ev.goal.text) : ""}</div>`;
    }
    if (ev.card === "watch") {
      const bits = [];
      if (ev.visits) bits.push(`${ev.visits.toLocaleString()} ${ev.visits === 1 ? "live" : "lives"}`);
      if (ev.streak > 1) bits.push(`${ev.streak} Stream streak`);
      if (ev.need) more = `<div class="mo-vbar${ev.need.done ? " done" : ""}"><i data-w="${ev.need.part * 100}"></i></div><div class="mo-vsmall${ev.need.done ? " done" : ""}">${esc(ev.need.text)}</div>`;
      if (bits.length) more += `<div class="mo-vsmall">${bits.join(", ")}</div>`;
    }
    el.innerHTML = picOf(p) + `<div class="mo-vtext"><div class="mo-vtitle">${esc(ev.title)}</div>`
      + (ev.card === "watch" ? `<div class="mo-vsmall">has watched for</div>` : "") + `<div class="mo-vline">${esc(ev.line)}</div>${more}</div>`
      + (fire > 1 ? `<span class="mo-flame">${FLAME}<b${fire > 99 ? ' class="long"' : ""}>${fire}</b></span>` : "");
    fixPic(el, p);
    const bar = el.querySelector(".mo-vbar i");
    if (bar) requestAnimationFrame(() => requestAnimationFrame(() => { bar.style.width = bar.dataset.w + "%"; }));
    return show(host, el, ev.seconds || 4);
  }

  function welcome(host, ev, opts) {
    css();
    opts = opts || {};
    const p = ev.person || {}, el = document.createElement("div");
    el.className = "mo-hi";
    el.style.setProperty("--c", ev.card === "away" ? "#b483ff" : "#25f4ee");
    tint(el, ev.color);
    el.innerHTML = `<div class="mo-hibox"><div class="mo-hipic">${picOf(p)}<span class="mo-wave" aria-hidden="true">👋</span></div>
      <div class="mo-hititle">${esc(ev.title)}</div><div class="mo-hiname">${esc(p.name)}</div><div class="mo-hiline">${esc(ev.line)}</div></div>`;
    fixPic(el, p);
    if (ev.card === "new") burst(opts.burst || host, { fx: "confetti" }, opts);
    return show(host, el, ev.seconds || 6);
  }

  function goal(host, ev, opts) {
    css();
    const el = document.createElement("div"), what = ev.kind === "shares" ? "shares" : "likes";
    el.className = "mo-hi";
    el.style.setProperty("--c", "#ffc34d");
    tint(el, ev.color);
    el.innerHTML = `<div class="mo-hibox"><div class="mo-hititle">${Number(ev.at).toLocaleString()} ${what}!</div>`
      + `<div class="mo-hiname long">${esc(ev.text || "Goal reached")}</div>`
      + (ev.next ? `<div class="mo-hinext">Next: ${Number(ev.next.at).toLocaleString()} ${what}${ev.next.text ? ", " + esc(ev.next.text) : ""}</div>` : "") + `</div>`;
    opts = opts || {};
    if (ev.confetti) burst(opts.burst || host, { fx: "confetti" }, opts);
    return show(host, el, ev.seconds || 6);
  }

  window.Moments = { video, like, gift, streak, viewer, welcome, goal };
})();
