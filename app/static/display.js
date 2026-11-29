(() => {
  const q = new URLSearchParams(location.search);
  const FORCE_MUTE = q.get('mute') === '1';
  const $ = (id) => document.getElementById(id);
  const stage = $('stage');

  // ---------- scale the 720x768 game panel to fill the window with no black bars: first try to resize the
  // window to the panel's shape (works in the display.bat app window), then scale to cover, cropping any sliver left over
  function fit() {
    const s = Math.max(innerWidth / 720, innerHeight / 768);
    stage.style.transform = `scale(${s})`;
    stage.style.left = (innerWidth - 720 * s) / 2 + 'px';
    stage.style.top = (innerHeight - 768 * s) / 2 + 'px';
  }
  let snapTimer;
  function snap() {
    clearTimeout(snapTimer);
    snapTimer = setTimeout(() => {
      if (window.parent !== window) return;                 // the admin preview is an iframe; leave it alone
      const dh = Math.round(innerWidth * 768 / 720) - innerHeight;
      if (Math.abs(dh) > 1) try { resizeBy(0, dh); } catch (e) {}
    }, 250);
  }
  addEventListener('resize', snap); snap();
  addEventListener('resize', fit); fit();

  // ---------- language: always Spanglish (both languages, English first). The server sends game text already combined; these are the page's own words.
  const UI = {
    today: ['PUZZLES TODAY', 'ACERTIJOS HOY'], spinning: ['DROPPING...', 'CAYENDO...'], time: ['TIME!', '¡TIEMPO!'],
    gate: ['Click anywhere to enable sound', 'Haz clic para activar el sonido'],
  };
  const tr = (key, sep) => UI[key][0] + sep + UI[key][1];

  // ---------- audio gate (browsers block autoplay until the page is clicked once)
  const gate = $('gate');
  function checkGate() { gate.textContent = tr('gate', '\n'); gate.classList.toggle('hide', FORCE_MUTE || SFX.ctx.state === 'running'); }
  SFX.ctx.onstatechange = checkGate;
  gate.addEventListener('click', () => SFX.ctx.resume().then(checkGate));
  addEventListener('pointerdown', () => SFX.ctx.resume());
  setTimeout(checkGate, 300);

  // ---------- plinko board
  // Drawn at 2x (544x608) and shown at 272x304 in the left column. A puck drops in at the top, bounces down 10 rows of
  // pegs and lands in one of the slots at the bottom; the server picks the slot, and the puck's zig-zag path to it is
  // built here from the server's seed (so every display replays the same drop).
  const canvas = $('plinko'), cx = canvas.getContext('2d');
  const PW = 272, PH = 304, ROWS = 10, BIN_H = 70, BIN_Y = PH - BIN_H, TOP = 30, ROW_H = 19, PUCK_R = 4.6, PEG_R = 2.3, TAU = Math.PI * 2;
  const PALETTE = ['#e8352f', '#f5c518', '#2b78e4', '#2fb257', '#ee7d1a', '#9b4fd6', '#18b5c9', '#e65c9c'];
  let wedges = [];
  let latest = null;                 // newest state from the server
  let anim = null;                   // {t0, dur, segs, done}
  let puck = null;                   // {x, y} while falling
  const flashes = [];                // pegs the puck just hit: {x, y, t}
  const slotW = () => PW / (wedges.length || 16);
  const pegY = (r) => TOP + r * ROW_H;

  function wedgeStyle(w, i) {
    if (w.type === 'bankrupt') return ['#111', '#fff'];
    if (w.type === 'lose') return ['#f4f4f4', '#111'];
    if (w.type === 'free') return ['#8a3ffc', '#fff'];
    if (w.type === 'karaoke') return ['#c2185b', '#fff'];
    if (w.type === 'pinball') return ['#00897b', '#fff'];
    if (w.type === 'recess') return ['#4fc3f7', '#06283d'];
    if (w.type === 'truth') return ['#3f2b96', '#fff'];
    const c = PALETTE[i % PALETTE.length];
    return [c, c === '#f5c518' ? '#111' : '#fff'];
  }

  function rng(seed) {                // small seeded PRNG (mulberry32)
    let a = seed >>> 0;
    return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  // Positions are in half-slot units: slot centres are odd (2k+1), slot edges even. The puck lands on a peg row at q[r], then
  // bounces half a slot left or right onto the next row. It starts above a slot centre and has to finish over the target.
  function makePath(seed, target, n) {
    const rnd = rng(seed), tpos = 2 * target + 1, starts = [];
    for (let k = 0; k < n; k++) { const d = tpos - (2 * k + 1); if (Math.abs(d) <= ROWS) starts.push(2 * k + 1); }
    for (let tries = 0; tries < 60; tries++) {
      const s = starts[Math.floor(rnd() * starts.length)], d = tpos - s, ups = (ROWS + d) / 2;
      const steps = Array.from({ length: ROWS }, (_, i) => (i < ups ? 1 : -1));
      for (let i = steps.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [steps[i], steps[j]] = [steps[j], steps[i]]; }
      const q = [s]; let ok = true;
      for (const st of steps) { q.push(q[q.length - 1] + st); if (q[q.length - 1] <= 0 || q[q.length - 1] >= 2 * n) ok = false; }
      if (ok) return q;
    }
    const s = starts[0], dir = Math.sign(tpos - s) || 1, q = [s];   // fallback: walk straight toward the slot, then wiggle in place
    for (let i = 0; i < ROWS; i++) q.push(q[i] + (q[i] === tpos ? (i % 2 ? -dir : dir) : dir));
    q[ROWS] = tpos;
    return q;
  }

  function startSpin(spin, done) {
    const n = wedges.length, hw = PW / n / 2, q = makePath(spin.seed, spin.index, n);
    const X = (j) => q[j] * hw, land = (j) => ({ x: X(j), y: pegY(j) - PEG_R - PUCK_R });
    const segs = [{ from: { x: X(0), y: PUCK_R + 3 }, to: land(0), w: 1.2, kind: 'fall', peg: 0 }];
    for (let j = 1; j < ROWS; j++) segs.push({ from: land(j - 1), to: land(j), w: 1, kind: 'hop', peg: j });
    segs.push({ from: land(ROWS - 1), to: { x: X(ROWS), y: BIN_Y + 18 }, w: 1.5, kind: 'fall', peg: -1 });
    anim = { t0: performance.now(), dur: spin.duration * 1000, segs, total: segs.reduce((a, s) => a + s.w, 0), seg: -1, done };
    flashes.length = 0;
  }

  function stepAnim(now) {
    if (!anim) return;
    const t = Math.min(1, (now - anim.t0) / anim.dur) * anim.total;
    let acc = 0, i = 0;
    while (i < anim.segs.length - 1 && t >= acc + anim.segs[i].w) { acc += anim.segs[i].w; i++; }
    const sg = anim.segs[i], u = Math.min(1, (t - acc) / sg.w);
    // the puck has just reached the peg at the end of every earlier segment: click + flash for each one it passed
    while (anim.seg < i) {
      anim.seg++;
      if (anim.seg > 0) { const p = anim.segs[anim.seg - 1]; if (p.peg >= 0) { flashes.push({ x: p.to.x, y: p.to.y + PUCK_R + PEG_R, t: now }); SFX.tick(); } }
    }
    const e = sg.kind === 'fall' ? u * u : u;
    const hop = sg.kind === 'hop' ? -7 * 4 * u * (1 - u) : 0;
    puck = { x: sg.from.x + (sg.to.x - sg.from.x) * (sg.kind === 'fall' ? u : (u < 0.5 ? 2 * u * u : 1 - 2 * (1 - u) * (1 - u))), y: sg.from.y + (sg.to.y - sg.from.y) * e + hop };
    if (now - anim.t0 >= anim.dur) {
      const done = anim.done; anim = null; puck = null; done && done();
    }
  }

  function drawPuck(x, y, glow) {
    cx.save();
    if (glow) { cx.shadowColor = '#fff6b0'; cx.shadowBlur = 10; }
    const g = cx.createRadialGradient(x - 1.5, y - 1.5, 0.5, x, y, PUCK_R + 1);
    g.addColorStop(0, '#fffbe0'); g.addColorStop(1, '#e0a010');
    cx.beginPath(); cx.arc(x, y, PUCK_R, 0, TAU); cx.fillStyle = g; cx.fill();
    cx.lineWidth = 1.2; cx.strokeStyle = '#7a4a00'; cx.stroke();
    cx.restore();
  }

  function drawBoard(now) {
    cx.setTransform(2, 0, 0, 2, 0, 0);
    cx.clearRect(0, 0, PW, PH);
    const n = wedges.length || 16, sw = PW / n, landed = anim || !latest || latest.wedge == null ? -1 : latest.wedge;
    // backboard
    cx.fillStyle = '#0a1a52'; cx.beginPath(); cx.roundRect(0, 0, PW, PH, 10); cx.fill();
    const bg = cx.createLinearGradient(0, 0, 0, BIN_Y); bg.addColorStop(0, '#16358f'); bg.addColorStop(1, '#0c2166');
    cx.fillStyle = bg; cx.beginPath(); cx.roundRect(0, 0, PW, BIN_Y + 10, [10, 10, 0, 0]); cx.fill();
    // pegs: even rows sit over slot centres, odd rows over the dividers
    for (let r = 0; r < ROWS; r++) {
      const y = pegY(r), cols = r % 2 === 0 ? n : n - 1;
      for (let k = 0; k < cols; k++) {
        const x = r % 2 === 0 ? (k + 0.5) * sw : (k + 1) * sw;
        cx.beginPath(); cx.arc(x, y, PEG_R, 0, TAU); cx.fillStyle = '#e6edf8'; cx.fill();
        cx.beginPath(); cx.arc(x - 0.6, y - 0.6, PEG_R * 0.45, 0, TAU); cx.fillStyle = '#fff'; cx.fill();
      }
    }
    for (const f of flashes) {
      const a = 1 - (now - f.t) / 220;
      if (a > 0) { cx.beginPath(); cx.arc(f.x, f.y, PEG_R + 4 * a, 0, TAU); cx.fillStyle = `rgba(255,236,150,${0.75 * a})`; cx.fill(); }
    }
    while (flashes.length && now - flashes[0].t > 240) flashes.shift();
    // slots (labels read bottom-to-top so they fit the narrow bins)
    for (let i = 0; i < n; i++) {
      const w = wedges[i], [bgc, fg] = w ? wedgeStyle(w, i) : ['#345', '#fff'], x = i * sw;
      cx.fillStyle = bgc; cx.fillRect(x, BIN_Y, sw, BIN_H);
      cx.fillStyle = 'rgba(0,0,0,.18)'; cx.fillRect(x, BIN_Y, sw, 5);
      if (w) {
        const label = w.label.split('\n')[0];
        cx.save(); cx.translate(x + sw / 2, BIN_Y + BIN_H / 2 + 2); cx.rotate(-Math.PI / 2);
        cx.fillStyle = fg; cx.textAlign = 'center'; cx.textBaseline = 'middle';
        cx.font = 'bold 10px Arial'; const wd = cx.measureText(label).width;
        cx.font = `bold ${Math.max(8, Math.min(13, sw - 3, (BIN_H - 12) / wd * 10))}px Arial`;
        cx.fillText(label, 0, 0);
        cx.restore();
      }
    }
    cx.strokeStyle = '#f2c230'; cx.lineWidth = 1.5;                       // dividers
    for (let i = 0; i <= n; i++) { cx.beginPath(); cx.moveTo(i * sw, BIN_Y); cx.lineTo(i * sw, PH); cx.stroke(); }
    if (landed >= 0 && landed < n) {                                     // the slot the puck landed in
      const pulse = 0.5 + 0.5 * Math.sin(now / 160);
      cx.fillStyle = `rgba(255,255,255,${0.10 + 0.18 * pulse})`; cx.fillRect(landed * sw, BIN_Y, sw, BIN_H);
      cx.strokeStyle = '#fff'; cx.lineWidth = 2.5; cx.strokeRect(landed * sw + 1, BIN_Y + 1, sw - 2, BIN_H - 2);
      drawPuck((landed + 0.5) * sw, BIN_Y + 18, true);
    }
    if (puck) drawPuck(puck.x, puck.y, true);
    cx.strokeStyle = '#f2c230'; cx.lineWidth = 3; cx.beginPath(); cx.roundRect(1.5, 1.5, PW - 3, PH - 3, 10); cx.stroke();
  }

  let lastFrame = 0;
  function tick(now) {
    lastFrame = performance.now();
    stepAnim(now);
    drawBoard(now);
    tickTimer(now);
  }
  function frame(now) { tick(performance.now()); requestAnimationFrame(frame); }
  // A covered/hidden window can stop animation frames. Keep the game moving anyway (puck result, timer, reveals).
  setInterval(() => { if (performance.now() - lastFrame > 400) tick(performance.now()); }, 200);

  // ---------- board
  const boardEl = $('board');
  let curPuzzle = undefined, cells = [];
  const EMPTY = [12, 14, 14, 12].map((n) => Array.from({ length: n }, () => ({ c: '', s: 'off' })));

  function buildBoard(board, animate) {
    boardEl.innerHTML = ''; cells = []; queue.length = 0;
    const order = [];
    (board.length ? board : EMPTY).forEach((row) => {
      const r = document.createElement('div'); r.className = 'row'; const rc = [];
      row.forEach((c) => {
        const el = document.createElement('div');
        el.className = 'cell ' + c.s; el.dataset.s = c.s; el.textContent = c.s === 'shown' ? c.c : '';
        if (animate && c.s !== 'off') { el.classList.add('pre'); order.push(el); }
        r.appendChild(el); rc.push(el);
      });
      boardEl.appendChild(r); cells.push(rc);
    });
    order.forEach((el, i) => setTimeout(() => el.classList.remove('pre'), 60 + i * 45));
  }

  function updateBoard(st, fast) {
    // a new round always rebuilds the board, even if the host replays the very same puzzle
    const key = st.round + ':' + st.puzzle_id;
    if (key !== curPuzzle) {
      const first = curPuzzle === undefined;
      curPuzzle = key;
      buildBoard(st.board, !first && st.puzzle_id);
      return;
    }
    const fresh = [];
    st.board.forEach((row, ri) => row.forEach((c, ci) => {
      const el = cells[ri] && cells[ri][ci];
      if (!el || c.s !== 'shown' || el.dataset.s !== 'hidden') return;
      el.dataset.s = 'shown';
      fresh.push({ el, c: c.c });
    }));
    if (fast) {                              // solved / revealed: no robot, just flip them all quickly
      fresh.forEach((f, i) => setTimeout(() => reveal(f), i * 140));
    } else if (fresh.length) {               // the robot taps them in whatever order it feels like
      for (let i = fresh.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [fresh[i], fresh[j]] = [fresh[j], fresh[i]]; }
      queue.push(...fresh);
      runQueue();
    }
  }

  // ---------- robot letter reveals
  const queue = [];
  let running = false;
  function bonk(el) { el.classList.add('bonk'); setTimeout(() => el.classList.remove('bonk'), 450); }
  function reveal(f) {
    if (f.demo) return bonk(f.el);                 // "Test robot" button: just poke the tile
    if (!f.el.isConnected || f.el.textContent) return;
    f.el.textContent = f.c; f.el.classList.add('flip'); SFX.ding();
  }
  const allTiles = () => cells.flat().filter((e) => e.dataset.s !== 'off');
  function robotDemo() {                           // admin "Test robot": no game effect
    const tiles = allTiles().length ? allTiles() : cells.flat();
    if (!tiles.length) return;
    queue.push({ el: tiles[Math.floor(Math.random() * tiles.length)], demo: true });
    runQueue();
  }
  async function runQueue() {
    if (running) return;
    running = true;
    try {
      do {
        while (queue.length) {
          const f = queue.shift();
          if (!f.el.isConnected) continue;
          try {
            // never let a stuck robot block the board: after 10s just reveal the tile
            await Promise.race([Robot.tap(f.el, () => reveal(f), allTiles()),
              new Promise((_, no) => setTimeout(() => no(new Error('robot timed out')), 10000))]);
          } catch (e) { console.warn('robot failed', e); Robot.reset(); reveal(f); }   // never leave a tile hidden
        }
        try { await Robot.leave(); } catch (e) { console.warn('robot leave failed', e); }
      } while (queue.length);
    } finally { running = false; }
  }

  // ---------- players / text
  function renderPlayers(st) {
    const pts = (v) => String(v);
    const el = $('players');
    el.className = st.players.length > 3 ? 'two' : '';
    el.innerHTML = st.players.map((p, i) =>
      `<div class="pl c${i % 6}${i === st.turn && !['signup', 'idle', 'round_over'].includes(st.phase) ? ' active' : ''}">` +
      `<div class="id"><div class="name">${esc(p.name)}</div></div>` +
      `<div class="round">${pts(p.round)}</div></div>`).join('');
  }

  // ---------- puzzles finished today
  const todayEl = $('today');
  function renderToday(st) {
    todayEl.querySelector('.tl').textContent = tr('today', '\n');
    todayEl.querySelector('.tn').textContent = st.puzzles_today || 0;
  }

  // ---------- volunteer card (before the first game): what it is, how to join, how many more we need
  const suEl = $('signup');
  function renderSignup(st) {
    const f = st.signup;
    suEl.classList.toggle('on', !!f);
    if (!f) return;
    const two = (t) => esc(t).replace(/\n/g, '<br>');
    suEl.querySelector('.st').innerHTML = two(f.title);
    suEl.querySelector('.sw').innerHTML = two(f.what);
    suEl.querySelector('.sh').innerHTML = two(f.how);
    suEl.querySelector('.sc').innerHTML = two(f.count);
  }

  // ---------- fun space card (karaoke / pinball / recess / truth): stays up until the host continues
  const funEl = $('fun'), fcEl = funEl.querySelector('.fc');
  let FC = null;                                // recess countdown (the host still has to continue by hand)
  function tickRecess(now) {
    if (!FC) return;
    const left = Math.max(0, Math.ceil((FC.deadline - now) / 1000));
    const txt = left === 0 ? tr('time', ' / ') : Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
    if (fcEl.textContent !== txt) fcEl.textContent = txt;
    fcEl.classList.toggle('out', left === 0);
  }
  function renderFun(st) {
    const f = st.fun;
    funEl.classList.toggle('on', !!f);
    if (!f) return;
    funEl.querySelector('.fw').textContent = f.who.replace(/\n/g, ' / ');
    funEl.querySelector('.fi').textContent = f.icon;
    funEl.querySelector('.ft').textContent = f.title;
    funEl.querySelector('.fs').textContent = f.sub;
    if (f.countdown) {
      if (!FC || FC.id !== f.countdown.id) FC = { id: f.countdown.id };
      FC.deadline = performance.now() + f.countdown.left * 1000;
    } else { FC = null; fcEl.textContent = ''; }
  }

  // ---------- available letters (always visible)
  const VOWELS = 'AEIOU';
  const lettersEl = $('letters');
  let lettersFor = '';
  function buildLetters(withN) {                // Ñ only appears when Spanish is on
    const key = withN ? 'n' : '-';
    if (key === lettersFor) return;
    lettersFor = key;
    const all = withN ? 'ABCDEFGHIJKLMNÑOPQRSTUVWXYZ' : 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
    lettersEl.style.gridTemplateColumns = `repeat(${withN ? 14 : 13}, 1fr)`;
    lettersEl.innerHTML = [...all].map((l) =>
      `<div class="lt${VOWELS.includes(l) ? ' v' : ''}" data-l="${l}">${l}</div>`).join('');
  }
  function renderLetters(st) {
    buildLetters(st.puzzle_lang === 'es');
    // while a letter is being called: glow the ones that can be picked, grey out the rest that are still in play
    const calling = st.phase === 'consonant' || st.phase === 'vowel';
    lettersEl.querySelectorAll('.lt').forEach((e) => {
      const l = e.dataset.l, isV = VOWELS.includes(l), used = st.used.includes(l);
      const callable = calling && !used && (st.phase === 'vowel' ? isV : st.free || !isV);
      e.classList.toggle('used', used);
      e.classList.toggle('pick', callable);
      e.classList.toggle('locked', calling && !used && !callable);
    });
  }

  // ---------- the current player's options
  function renderChoices(st, spinning) {
    const c = st.choices;
    const chips = spinning ? [{ label: tr('spinning', '\n'), state: 'info' }] : c.options;
    const many = !spinning && chips.length >= 3 && chips[0].id === 'consonant';   // after a hit: keep guessing + vowel + solve
    $('choices').className = 'bi' + (many ? ' many' : '');
    $('choices').innerHTML =
      (c.who ? `<div class="who c${c.turn % 6}">${esc(c.who)}</div>` : '') +
      chips.map((o) => `<div class="chip ${o.state}${o.id ? ' o-' + o.id : ''}">${esc(o.label)}</div>`).join('');
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  // ---------- turn timer bar (server says how long is left; we count down locally. The server ends the turn and
  // sends a 'timeout' event, which plays the chime)
  const timerEl = $('timer'), timerFill = $('timerfill'), timerTxt = $('timertxt');
  let T = null, timerShown = '';
  function setTimer(st, initial) {
    const t = st.timer;
    if (!t) { T = null; return; }
    if (!T || T.id !== t.id) T = { id: t.id, seconds: t.seconds };
    T.paused = !!t.paused;
    T.frozenLeft = t.left;
    T.deadline = performance.now() + t.left * 1000;
  }
  function tickTimer(now) {
    tickRecess(now);
    if (!T) { if (timerShown !== 'off') { timerEl.className = ''; timerShown = 'off'; } return; }
    const left = T.paused ? T.frozenLeft : (T.deadline - now) / 1000;
    const out = !T.paused && left <= 0;
    const frac = Math.max(0, Math.min(1, left / T.seconds));
    const secs = String(Math.ceil(Math.min(left, T.seconds)));
    const txt = out ? tr('time', ' / ') : T.paused ? '\u23F8 ' + secs : secs;
    const cls = 'on' + (T.paused ? ' paused' : out ? ' out' : frac <= 0.3 ? ' low' : frac <= 0.6 ? ' mid' : '');
    if (timerEl.className !== cls) timerEl.className = cls;
    if (txt !== timerTxt.textContent) timerTxt.textContent = txt;
    timerFill.style.width = frac * 100 + '%';
    timerShown = 'on';
  }

  // ---------- events -> sounds
  const SOUND = { bankrupt: 'bankrupt', lose_turn: 'lose', free_play: 'free', vowel: 'vowel', solve: 'solve',
                  new_puzzle: 'puzzle', miss: 'buzz', timeout: 'timeup', fun: 'fun' };
  let seenSeq = null, seenSpin = null, animating = false;
  

  function render(st, initial) {
    renderSignup(st);
    checkGate();
    const events = st.events.filter((e) => seenSeq !== null && e.seq > seenSeq && !initial);
    seenSeq = st.events.length ? st.events[st.events.length - 1].seq : (seenSeq || 0);
    const fast = events.some((e) => e.type === 'solve' || e.type === 'reveal_all');
    events.forEach((e) => {
      if (e.type === 'sfx') { if (e.name === 'robot') robotDemo(); else SFX.play(e.name); }
      else if (SOUND[e.type]) SFX.play(SOUND[e.type]);
    });
    renderFun(st);
    renderToday(st);
    renderPlayers(st);
    renderLetters(st);
    renderChoices(st, false);
    updateBoard(st, fast);
    $('cat').innerHTML = esc(st.category) || '&nbsp;';
    $('hint').innerHTML = (st.hint_tag ? `<b class="tag">${esc(st.hint_tag).replace(/\n/g, ' / ')}</b>` : '') +
      (st.hint_tag && st.hint ? ' &middot; ' : '') + esc(st.hint || '');
    $('msg').textContent = st.message || '';
    SFX.setVolume(st.settings.volume, st.settings.muted || FORCE_MUTE);
  }

  function onState(st) {
    latest = st;
    setTimer(st, seenSpin === null);
    if (seenSpin === null) {            // first message after (re)connect: don't replay history
      wedges = st.wedges;
      seenSpin = st.spin ? st.spin.seq : 0;
      render(st, true);
      return;
    }
    if (JSON.stringify(st.wedges) !== JSON.stringify(wedges)) wedges = st.wedges;
    if (st.spin && st.spin.seq > seenSpin) {
      seenSpin = st.spin.seq;
      animating = true;
      renderChoices(st, true);      // "DROPPING..." until the puck lands, then the real options appear
      startSpin(st.spin, () => { animating = false; render(latest, false); });
      return;
    }
    if (!animating) render(st, false);
  }

  // ---------- websocket with auto-reconnect
  function connect() {
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?role=display`);
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.type === 'state') onState(m); };
    ws.onclose = () => { seenSpin = null; setTimeout(connect, 1000); };
  }

  stage.classList.add('bi');
  document.documentElement.lang = 'en';
  buildBoard([], false);
  requestAnimationFrame(frame);
  connect();
})();
