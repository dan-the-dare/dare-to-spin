(() => {
  const q = new URLSearchParams(location.search);
  const FORCE_MUTE = q.get('mute') === '1';
  const $ = (id) => document.getElementById(id);
  const stage = $('stage');

  // ---------- scale the 720x768 game panel to fill the window (any window of that shape fits it exactly)
  function fit() {
    const s = Math.min(innerWidth / 720, innerHeight / 768);
    stage.style.transform = `scale(${s})`;
    stage.style.left = (innerWidth - 720 * s) / 2 + 'px';
    stage.style.top = (innerHeight - 768 * s) / 2 + 'px';
  }
  addEventListener('resize', fit); fit();

  // ---------- language (en | es | spanglish). The server sends game text already translated; these are the page's own words.
  const UI = {
    today: ['PUZZLES TODAY', 'ACERTIJOS HOY'], bank: ['BANK', 'BANCO'], spinning: ['SPINNING...', 'GIRANDO...'], time: ['TIME!', '¡TIEMPO!'],
    gate: ['Click anywhere to enable sound', 'Haz clic para activar el sonido'],
  };
  let LANG = 'en';
  const tr = (key, sep) => (LANG === 'es' ? UI[key][1] : LANG === 'spanglish' ? UI[key][0] + sep + UI[key][1] : UI[key][0]);

  // ---------- audio gate (browsers block autoplay until the page is clicked once)
  const gate = $('gate');
  function checkGate() { gate.textContent = tr('gate', '\n'); gate.classList.toggle('hide', FORCE_MUTE || SFX.ctx.state === 'running'); }
  SFX.ctx.onstatechange = checkGate;
  gate.addEventListener('click', () => SFX.ctx.resume().then(checkGate));
  addEventListener('pointerdown', () => SFX.ctx.resume());
  setTimeout(checkGate, 300);

  // ---------- wheel
  const canvas = $('wheel'), cx = canvas.getContext('2d');
  // Zoomed wheel: only the top ~40% is visible. The wheel is drawn K times bigger on a 552x440 canvas (shown at 276x220)
  // with its centre far below the bottom edge; the pointer sits at the top.
  const K = 2.8, R = 168, CX = 276, CY = 40 + (R + 9) * K, TAU = Math.PI * 2;
  const PALETTE = ['#e8352f', '#f5c518', '#2b78e4', '#2fb257', '#ee7d1a', '#9b4fd6', '#18b5c9', '#e65c9c'];
  let wedges = [];
  let rot = 0;                       // current wheel rotation (radians, clockwise)
  let anim = null;                   // {from,to,t0,dur}
  let flap = 0;                      // last tick time for pointer wiggle
  let lastIdx = 0;

  const wedgeIdxAt = (r) => {
    if (!wedges.length) return 0;
    const w = TAU / wedges.length;
    return Math.floor((((-r) % TAU) + TAU) % TAU / w) % wedges.length;
  };

  function wedgeStyle(w, i) {
    if (w.type === 'bankrupt') return ['#111', '#fff'];
    if (w.type === 'lose') return ['#f4f4f4', '#111'];
    if (w.type === 'free') return ['#8a3ffc', '#fff'];
    if (w.type === 'karaoke') return ['#c2185b', '#fff'];
    if (w.type === 'donation') return ['#0d6e3f', '#ffe27a'];
    if (w.type === 'recess') return ['#4fc3f7', '#06283d'];
    if (w.type === 'truth') return ['#3f2b96', '#fff'];
    const c = PALETTE[i % PALETTE.length];
    return [c, c === '#f5c518' ? '#111' : '#fff'];
  }

  function drawWheel(now) {
    cx.clearRect(0, 0, canvas.width, canvas.height);
    const n = wedges.length || 24, w = TAU / n;
    cx.save();
    cx.translate(CX, CY);
    cx.scale(K, K);
    // rim
    cx.beginPath(); cx.arc(0, 0, R + 9, 0, TAU); cx.fillStyle = '#f2c230'; cx.fill();
    cx.save(); cx.rotate(rot);
    for (let i = 0; i < n; i++) {
      const a0 = -Math.PI / 2 + i * w, a1 = a0 + w;
      const [bg, fg] = wedges.length ? wedgeStyle(wedges[i], i) : ['#345', '#fff'];
      cx.beginPath(); cx.moveTo(0, 0); cx.arc(0, 0, R, a0, a1); cx.closePath();
      cx.fillStyle = bg; cx.fill();
      cx.strokeStyle = 'rgba(0,0,0,.55)'; cx.lineWidth = 1.5; cx.stroke();
      if (wedges.length) {
        cx.save(); cx.rotate(a0 + w / 2);
        cx.fillStyle = fg; cx.textAlign = 'right'; cx.textBaseline = 'middle';
        const lines = wedges[i].label.split('\n');
        if (lines.length > 1) {                      // Spanglish: English on top, Spanish below, both small
          cx.font = 'bold 12px Arial';
          lines.forEach((ln, k) => cx.fillText(ln, R - 12, (k - (lines.length - 1) / 2) * 13));
        } else {
          const label = lines[0];
          cx.font = label.length > 5 ? 'bold 15px Arial' : 'bold 21px Arial Black, Arial';
          if (label === 'LOSE A TURN' || label === 'PIERDE TURNO') { cx.font = 'bold 13px Arial'; }
          cx.fillText(label, R - 12, 0);
        }
        cx.restore();
      }
      // peg
      cx.beginPath(); cx.arc(Math.cos(a0) * (R - 4), Math.sin(a0) * (R - 4), 3.2, 0, TAU);
      cx.fillStyle = '#fff'; cx.fill();
    }
    cx.restore();
    // hub
    const hub = cx.createRadialGradient(0, 0, 2, 0, 0, 26);
    hub.addColorStop(0, '#fff6c8'); hub.addColorStop(1, '#c99a14');
    cx.beginPath(); cx.arc(0, 0, 26, 0, TAU); cx.fillStyle = hub; cx.fill();
    cx.restore();

    // pointer (flapper) at top, wiggles on each tick
    const wig = Math.max(0, 1 - (now - flap) / 130);
    cx.save(); cx.translate(CX, 34); cx.scale(1.7, 1.7); cx.rotate(wig * 0.5);
    cx.beginPath(); cx.moveTo(-13, -26); cx.lineTo(13, -26); cx.lineTo(0, 24); cx.closePath();
    cx.fillStyle = '#fff'; cx.fill(); cx.lineWidth = 3; cx.strokeStyle = '#b00'; cx.stroke();
    cx.restore();
  }

  const easeOut = (x) => 1 - Math.pow(1 - x, 4);
  let lastFrame = 0;
  function tick(now) {
    lastFrame = performance.now();
    if (anim) {
      const p = Math.min(1, (now - anim.t0) / anim.dur);
      rot = anim.from + (anim.to - anim.from) * easeOut(p);
      const idx = wedgeIdxAt(rot);
      if (idx !== lastIdx) { lastIdx = idx; flap = now; SFX.tick(); }
      if (p >= 1) { const done = anim.done; anim = null; done && done(); }
    }
    drawWheel(now);
    tickTimer(now);
  }
  function frame(now) { tick(now); requestAnimationFrame(frame); }
  // A covered/hidden window can stop animation frames. Keep the game moving anyway (wheel result, timer, reveals).
  setInterval(() => { if (performance.now() - lastFrame > 400) tick(performance.now()); }, 200);

  function startSpin(spin, done) {
    const n = wedges.length, w = TAU / n;
    const desired = ((-(spin.index + 0.5 + spin.offset) * w) % TAU + TAU) % TAU;
    const cur = ((rot % TAU) + TAU) % TAU;
    const delta = ((desired - cur) % TAU + TAU) % TAU + spin.turns * TAU;
    anim = { from: rot, to: rot + delta, t0: performance.now(), dur: spin.duration * 1000, done };
    lastIdx = wedgeIdxAt(rot);
  }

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
    const money = (v) => (v < 0 ? '-$' + -v : '$' + v);
    const el = $('players');
    el.className = st.players.length > 3 ? 'two' : '';
    el.innerHTML = st.players.map((p, i) =>
      `<div class="pl c${i % 6}${i === st.turn && st.phase !== 'idle' && st.phase !== 'round_over' ? ' active' : ''}">` +
      `<div class="id"><div class="name">${esc(p.name)}</div><div class="total">${tr('bank', ' / ')} ${money(p.total)}</div></div>` +
      `<div class="round">${money(p.round)}</div></div>`).join('');
  }

  // ---------- puzzles finished today
  const todayEl = $('today');
  function renderToday(st) {
    todayEl.querySelector('.tl').textContent = tr('today', '\n');
    todayEl.querySelector('.tn').textContent = st.puzzles_today || 0;
  }

  // ---------- fun space card (karaoke / donation / recess / truth): stays up until the host continues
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
    buildLetters(LANG !== 'en');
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
    $('choices').className = (LANG === 'spanglish' ? 'bi' : '') + (many ? ' many' : '');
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
  let seenSeq = null, seenSpin = null, animating = false, latest = null;

  function render(st, initial) {
    LANG = st.settings.language || 'en';
    document.documentElement.lang = LANG === 'es' ? 'es' : 'en';
    stage.classList.toggle('bi', LANG === 'spanglish');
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
      renderChoices(st, true);      // "SPINNING..." until the wheel stops, then the real options appear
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

  buildBoard([], false);
  requestAnimationFrame(frame);
  connect();
})();
