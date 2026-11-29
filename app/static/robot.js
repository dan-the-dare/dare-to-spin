/* A cute, slightly chaotic robot that taps each letter tile to reveal it.
 *
 * Robot.tap(tileEl, onContact, allTileEls) -> Promise   (onContact runs at the moment of the tap)
 * Robot.leave() -> Promise                               (walks off when there is nothing left to do)
 *
 * About 1 appearance in 10 it wears a sash, cycling through SASH_TEXTS. Debug: ?sash=1 always, ?sash=0 never.
 */
const Robot = (() => {
  const stage = document.getElementById('stage');
  const FORCE = new URLSearchParams(location.search).get('sash');
  const SASH_ODDS = 1 / 10;
  const SASH_TEXTS = ['collect daily heart me!', 'follow plz!', 'tap tap tap!', 'share the live!'];
  let sashIdx = 0;
  const OOPS = ['oops!', 'wrong one!', 'bzzt?', 'my bad!', 'whoops', 'this one?'];
  const HAPPY = ['beep!', 'got it!', 'ta-da!', 'boop', 'easy!', 'bzzzt-yes!'];

  const SVG = `
<svg id="rb-svg" viewBox="0 0 100 130" overflow="visible" xmlns="http://www.w3.org/2000/svg">
  <g id="rb-arm" transform="translate(84 84) rotate(25)">
    <line id="rb-line" x1="0" y1="0" x2="0" y2="-26" stroke="#8f9bb0" stroke-width="7" stroke-linecap="round"/>
    <circle id="rb-hand" cx="0" cy="-26" r="8" fill="#f2c230" stroke="#9a7400" stroke-width="2"/>
  </g>
  <line x1="17" y1="84" x2="5" y2="106" stroke="#8f9bb0" stroke-width="7" stroke-linecap="round"/>
  <circle cx="5" cy="108" r="6.5" fill="#f2c230" stroke="#9a7400" stroke-width="2"/>
  <rect x="31" y="110" width="11" height="17" rx="4" fill="#8f9bb0"/>
  <rect x="58" y="110" width="11" height="12" rx="4" fill="#8f9bb0"/>
  <ellipse cx="36" cy="127" rx="10" ry="4" fill="#55627a"/>
  <ellipse cx="64" cy="122" rx="10" ry="4" fill="#55627a"/>
  <rect x="18" y="68" width="64" height="48" rx="11" fill="#c9d3e0" stroke="#55627a" stroke-width="3"/>
  <rect x="29" y="79" width="42" height="20" rx="5" fill="#2a3350"/>
  <circle cx="38" cy="89" r="3.6" fill="#ff5a5a"/><circle cx="50" cy="89" r="3.6" fill="#ffd23a"/><circle cx="62" cy="89" r="3.6" fill="#4ade80"/>
  <rect x="26" y="104" width="22" height="6" rx="2" fill="#f2c230" transform="rotate(-8 37 107)"/>
  <path d="M70 108 q9 7 -2 15" stroke="#e8354f" fill="none" stroke-width="2.5" stroke-linecap="round"/>
  <rect x="43" y="60" width="14" height="11" fill="#8f9bb0"/>
  <g id="rb-head" transform="rotate(-6 50 42)">
    <g id="rb-ant"><path d="M50 22 Q43 12 47 4" stroke="#55627a" stroke-width="3" fill="none" stroke-linecap="round"/>
      <circle cx="47" cy="4" r="5" fill="#ff5a5a" stroke="#8a1c1c" stroke-width="2"/></g>
    <rect x="22" y="20" width="56" height="42" rx="13" fill="#dfe7f1" stroke="#55627a" stroke-width="3"/>
    <circle cx="21" cy="42" r="4.5" fill="#8f9bb0"/><circle cx="79" cy="40" r="3.5" fill="#8f9bb0"/>
    <circle cx="38" cy="41" r="10.5" fill="#fff" stroke="#55627a" stroke-width="2"/>
    <g id="rb-pl"><circle cx="38" cy="41" r="4.6" fill="#222"/></g>
    <circle cx="64" cy="43" r="7.5" fill="#fff" stroke="#55627a" stroke-width="2"/>
    <g id="rb-pr"><circle cx="64" cy="43" r="3.4" fill="#222"/></g>
    <circle cx="30" cy="54" r="3" fill="#ffb3c1" opacity=".8"/><circle cx="71" cy="55" r="3" fill="#ffb3c1" opacity=".8"/>
    <polyline points="38,56 44,52 50,57 56,52 62,56" fill="none" stroke="#333" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
    <rect x="52" y="22" width="14" height="6" rx="2" fill="#f4c7a1" stroke="#c99a74" transform="rotate(25 59 25)"/>
  </g>
  <g id="rb-sash" display="none" transform="rotate(-14 50 94)">
    <rect x="-60" y="79" width="220" height="32" rx="5" fill="#e8354f" stroke="#7a1022" stroke-width="2.5"/>
    <text id="rb-sash-text" x="50" y="102" text-anchor="middle" font-family="Arial Black, Arial, sans-serif" font-weight="900" font-size="20"
          fill="#fff" textLength="196" lengthAdjust="spacingAndGlyphs"></text>
  </g>
</svg>
<div id="rb-bubble"></div>`;

  const el = document.createElement('div');
  el.id = 'robot';
  el.innerHTML = SVG;
  stage.appendChild(el);
  const $ = (id) => el.querySelector('#' + id);
  const svg = $('rb-svg'), arm = $('rb-arm'), line = $('rb-line'), hand = $('rb-hand');
  const pl = $('rb-pl'), pr = $('rb-pr'), sashEl = $('rb-sash'), bubble = $('rb-bubble');

  let active = false, wearing = false, S = 0.6, pos = { x: 740, y: 300 }, bubbleTimer = null;
  const REST = { len: 26, ang: 25 };

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const lerp = (a, b, p) => a + (b - a) * p;
  const ease = (p) => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);
  const pick = (a) => a[Math.floor(Math.random() * a.length)];
  // Animation frames can stop when the window is covered or hidden, so a timer drives the tween too
  // (whichever fires first runs the next step). The robot then still finishes instead of hanging.
  const tween = (ms, fn) => new Promise((res) => {
    const t0 = performance.now();
    let id = 0;
    const step = () => {
      const p = Math.min(1, (performance.now() - t0) / ms);
      fn(ease(p));
      if (p >= 1) { id = -1; res(); return; }
      const mine = ++id;
      const run = () => { if (id === mine) step(); };
      requestAnimationFrame(run);
      setTimeout(run, 120);
    };
    step();
  });

  function rect(e) {      // element box in 720x768 stage coordinates (works while the stage is scaled)
    const sr = stage.getBoundingClientRect(), k = sr.width / 720, r = e.getBoundingClientRect();
    return { x: (r.left - sr.left) / k, y: (r.top - sr.top) / k, w: r.width / k, h: r.height / k };
  }

  function setArm(len, ang) {
    arm.setAttribute('transform', `translate(84 84) rotate(${ang})`);
    line.setAttribute('y2', -len);
    hand.setAttribute('cy', -len);
  }

  function say(text, ms = 1200) {
    bubble.textContent = text;
    bubble.classList.add('show');
    clearTimeout(bubbleTimer);
    bubbleTimer = setTimeout(() => bubble.classList.remove('show'), ms);
  }

  function look(t) {      // googly eyes follow the target (a bit unevenly, of course)
    const cx = pos.x + 50 * S, cy = pos.y + 41 * S;
    const dx = Math.max(-1, Math.min(1, (t.x + t.w / 2 - cx) / 120)), dy = Math.max(-1, Math.min(1, (t.y + t.h / 2 - cy) / 120));
    pl.setAttribute('transform', `translate(${dx * 4.5} ${dy * 4.5})`);
    pr.setAttribute('transform', `translate(${dx * 2.5 + 0.5} ${dy * 2.5})`);
  }

  function place(t) {
    const w = 100 * S;
    const lo = wearing ? 60 * S + 2 : 2, hi = 718 - (wearing ? 160 * S : w);
    const x = Math.max(lo, Math.min(hi, t.x + t.w / 2 - 50 * S));
    pos = { x, y: t.y + t.h + 20 };
    el.style.transform = `translate(${x}px, ${pos.y}px)`;
  }

  function reach(t) {     // arm length/angle that puts the hand just inside the bottom of the tile
    const sx = pos.x + 84 * S, sy = pos.y + 84 * S;
    const dx = t.x + t.w / 2 - sx, dy = t.y + t.h - 6 - sy;
    return { len: Math.hypot(dx, dy) / S, ang: (Math.atan2(dx, -dy) * 180) / Math.PI };
  }

  async function ensure() {
    if (active) return;
    wearing = FORCE === '1' ? true : FORCE === '0' ? false : Math.random() < SASH_ODDS;
    S = wearing ? 0.8 : 0.6;
    el.style.width = 100 * S + 'px';
    el.style.height = 130 * S + 'px';
    if (wearing) $('rb-sash-text').textContent = SASH_TEXTS[sashIdx++ % SASH_TEXTS.length];
    sashEl.setAttribute('display', wearing ? 'inline' : 'none');
    setArm(REST.len, REST.ang);
    el.style.transition = 'none';
    pos = { x: 760, y: 330 };
    el.style.transform = `translate(${pos.x}px, ${pos.y}px)`;
    el.style.display = 'block';
    void el.offsetWidth;              // commit the off-screen start before enabling the slide-in
    el.style.transition = '';
    active = true;
  }

  async function hit(tile, onContact) {
    const t = rect(tile);
    setArm(REST.len, REST.ang);
    place(t);
    look(t);
    svg.classList.add('walking');
    await sleep(430);
    svg.classList.remove('walking');
    if (Math.random() < 0.07) {       // trips over its own foot
      svg.classList.add('trip'); await sleep(560); svg.classList.remove('trip');
    }
    const { len, ang } = reach(t);
    await tween(170, (p) => setArm(lerp(REST.len, len - 9, p), lerp(REST.ang, ang, p)));
    await tween(80, (p) => setArm(lerp(len - 9, len, p), ang));          // poke!
    onContact && onContact();
    await tween(90, (p) => setArm(lerp(len, len - 9, p), ang));
    await tween(160, (p) => setArm(lerp(len - 9, REST.len, p), lerp(ang, REST.ang, p)));
  }

  function dropBolt() {
    const b = document.createElement('div');
    b.className = 'rb-bolt';
    b.style.left = pos.x + 20 * S + 'px';
    b.style.top = pos.y + 90 * S + 'px';
    stage.appendChild(b);
    setTimeout(() => b.remove(), 1100);
  }

  async function tap(tile, onContact, all = []) {
    await ensure();
    const others = all.filter((c) => c !== tile);
    if (others.length && Math.random() < 0.22) {      // taps the wrong tile first
      const wrong = pick(others);
      await hit(wrong, () => { wrong.classList.add('bonk'); setTimeout(() => wrong.classList.remove('bonk'), 450); });
      say(pick(OOPS));
      await sleep(480);
    }
    await hit(tile, onContact);
    if (Math.random() < 0.18) say(pick(HAPPY), 900);
    if (Math.random() < 0.1) dropBolt();
    await sleep(120);
  }

  async function leave() {
    if (!active) return;
    if (wearing) {                                    // hang around so the sash can be read
      for (let i = 0; i < 4; i++) {
        const h = document.createElement('span');
        h.className = 'rb-heart'; h.textContent = '♥';
        h.style.left = 20 + Math.random() * 60 + '%';
        h.style.animationDelay = i * 0.35 + 's';
        el.appendChild(h);
        setTimeout(() => h.remove(), 2600);
      }
      await sleep(2400);
    }
    el.style.transform = `translate(${760}px, ${pos.y}px)`;
    svg.classList.add('walking');
    await sleep(520);
    svg.classList.remove('walking');
    el.style.display = 'none';
    active = false;
  }

  function reset() {                // emergency: hide the robot and forget its state
    active = false;
    el.style.display = 'none';
    svg.classList.remove('walking', 'trip');
  }

  return { tap, leave, reset };
})();
