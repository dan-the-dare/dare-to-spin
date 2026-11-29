(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const VOWELS = 'AEIOU';
  let S = null, spinUntil = 0, spinTimer = null, timerEnd = null, timerSecs = 0, timerPaused = false, timerFrozen = false, frozenLeft = null;

  // ---------- api
  let toastTimer;
  function toast(msg) {
    const t = $('toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 3000);
  }
  async function call(url, method, body) {
    try {
      const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { toast(j.error || j.detail || 'Error'); return null; }
      return j;
    } catch (e) { toast('Server unreachable'); return null; }
  }
  const act = (type, args = {}) => call('/api/action', 'POST', { type, ...args });

  // ---------- rendering
  const guard = (el) => el.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);

  function render() {
    const s = S, p = s.players[s.turn], spinning = Date.now() < spinUntil;
    const wedge = s.wedge != null ? s.wedges[s.wedge] : null;
    const cashWedge = wedge && s.phase === 'consonant';
    const label = { signup: 'Waiting for 3 volunteers - add each player as they join', idle: 'Add players, then start a puzzle', turn: 'DROP the puck, buy a vowel, or solve',
      consonant: (s.chain ? (s.free ? 'Correct! Call another letter' : `Correct! ${wedge ? wedge.label : ''} - call another consonant`) + ', or drop / buy a vowel / solve' : s.free ? 'FREE PLAY: call any letter' : `${wedge ? wedge.label : ''} - call a consonant`),
      vowel: 'Call a vowel', solving: 'Judge the solution', fun: 'FUN SPACE - do it, then continue',
      round_over: 'Round over - next puzzle?' }[s.phase];
    $('turnline').textContent = (p && s.phase !== 'idle' && s.phase !== 'signup' ? `${p.name}: ` : '') + (spinning ? 'puck dropping…' : label);
    $('hintline').textContent = s.puzzle_id ? `${s.category}${s.full_hint ? ' - hint: ' + s.full_hint : ''}` : '';
    // hide the answer so the host can play too; reveal it only when judging a solve (or once the round is over)
    $('answer').textContent = s.phase === 'solving' || s.phase === 'round_over' ? s.phrase || '' : '';

    const live = !['signup', 'idle', 'round_over'].includes(s.phase);
    const inTurn = (s.phase === 'turn' || (s.phase === 'consonant' && s.chain)) && !spinning;
    $('b-spin').disabled = !inTurn;
    $('b-vowel').disabled = !inTurn || !p || p.round < s.vowel_cost;
    $('b-solve').disabled = !inTurn;
    $('solverow').hidden = s.phase !== 'solving';
    $('funrow').hidden = s.phase !== 'fun';
    $('funnote').textContent = s.phase === 'fun' ? `${p.name} landed on ${s.fun.kind.toUpperCase()}: ${s.fun_note}` : '';
    $('b-fundone').disabled = spinning;
    $('b-cancel').disabled = !(s.phase === 'vowel' || s.phase === 'solving');
    $('b-pass').disabled = !live;
    $('todaytxt').textContent = `Puzzles done today: ${s.puzzles_today}`;
    $('b-resettoday').disabled = !s.puzzles_today;
    $('b-pausetimer').textContent = s.timer_frozen ? '▶ Resume timer' : '⏸ Pause timer';
    $('b-pausetimer').disabled = !s.settings.turn_timer;
    $('b-undo').disabled = !s.can_undo;
    $('b-showhint').disabled = !s.puzzle_id || !s.full_hint;
    $('b-showhint').textContent = s.hint_visible ? 'Hide hint on screen' : 'Show hint on screen';
    $('b-reveal').disabled = !live;

    // keypad
    const phrase = s.phrase || '';
    const canGuess = (s.phase === 'consonant' || s.phase === 'vowel') && !spinning;
    $('keypad').innerHTML = [...s.letters].map((l) => {
      const used = s.used.includes(l), isV = VOWELS.includes(l);
      const ok = canGuess && !used && (s.phase === 'vowel' ? isV : (s.free || !isV));
      return `<button data-l="${l}" class="${isV ? 'vowel ' : ''}${used ? 'used ' : ''}${used && phrase.includes(l) ? 'hit' : ''}" ${ok ? '' : 'disabled'}>${l}</button>`;
    }).join('');

    // players
    if (!guard($('players'))) {
      $('players').innerHTML = s.players.length
        ? '<div class="phead"><span></span><span>Name</span><span>Round</span><span>Banked</span></div>' +
          s.players.map((pl, i) => `<div class="prow${i === s.turn ? ' active' : ''}" data-i="${i}">
            <span class="dot">${i === s.turn ? '▶' : ''}</span>
            <input class="pn" value="${esc(pl.name)}" maxlength="16">
            <input class="pr" type="number" value="${pl.round}"><input class="pt" type="number" value="${pl.total}">
            <button class="turn" title="Give this player the turn">Turn</button><button class="del" title="Remove">✕</button></div>`).join('')
        : '<span class="muted">No players yet.</span>';
    }

    // puzzles
    $('pcount').textContent = `(${s.puzzles.filter((x) => !x.used).length} unused of ${s.puzzles.length})`;
    if (!guard($('puzzles'))) {
      $('puzzles').innerHTML = s.puzzles.map((z) => `<div class="pz${z.used ? ' used' : ''}" data-id="${z.id}">
        <input type="checkbox" class="used" title="Already used" ${z.used ? 'checked' : ''}>
        <input class="cat" value="${esc(z.category)}"><input class="phr" value="${esc(z.phrase)}">
        <input class="hnt" value="${esc(z.hint)}" placeholder="hint">
        <select class="lng" title="Language of this puzzle"><option value="en"${z.lang === 'es' ? '' : ' selected'}>EN</option><option value="es"${z.lang === 'es' ? ' selected' : ''}>ES</option></select>
        <span><button class="play">Play</button><button class="rm">✕</button></span></div>`).join('');
    }

    // settings (don't clobber what's being edited)
    const set = (el, fn) => { if (document.activeElement !== el) fn(el); };
    set($('volume'), (e) => (e.value = s.settings.volume));
    set($('turntimer'), (e) => (e.value = s.settings.turn_timer));
    $('muted').checked = s.settings.muted;
  }

  // ---------- websocket
  function connect() {
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?role=admin`);
    ws.onopen = () => { $('conn').textContent = 'connected'; $('conn').className = 'pill ok'; };
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type !== 'state') return;
      S = m;
      spinUntil = Date.now() + m.spin_left * 1000;
      timerEnd = m.timer ? Date.now() + m.timer.left * 1000 : null;
      timerSecs = m.timer ? m.timer.seconds : 0;
      timerPaused = !!m.timer_paused;
      timerFrozen = !!m.timer_frozen;
      frozenLeft = m.timer ? m.timer.left : null;
      clearTimeout(spinTimer);
      if (m.spin_left > 0) spinTimer = setTimeout(render, m.spin_left * 1000 + 50);
      render();
    };
    ws.onclose = () => { $('conn').textContent = 'disconnected'; $('conn').className = 'pill bad'; setTimeout(connect, 1000); };
  }

  // ---------- events
  $('b-spin').onclick = () => act('spin');
  $('b-vowel').onclick = () => act('buy_vowel');
  $('b-solve').onclick = () => act('solve_start');
  $('b-right').onclick = () => act('solve_result', { correct: true });
  $('b-wrong').onclick = () => act('solve_result', { correct: false });
  $('b-fundone').onclick = () => act('fun_done');
  $('b-pausetimer').onclick = () => act(S.timer_frozen ? 'resume_timer' : 'pause_timer');
  $('b-cancel').onclick = () => act('cancel');
  $('b-pass').onclick = () => act('pass_turn');
  $('b-undo').onclick = () => act('undo');
  $('b-next').onclick = () => act('new_puzzle');
  $('b-random').onclick = () => act('new_puzzle', { random: true });
  $('b-showhint').onclick = () => act('show_hint', { visible: !S.hint_visible });
  $('b-resettoday').onclick = () => {
    const b = $('b-resettoday');
    if (b.dataset.armed) { delete b.dataset.armed; b.textContent = 'Reset'; act('reset_puzzles_today'); return; }
    b.dataset.armed = 1; b.textContent = 'Click again to confirm';
    setTimeout(() => { b.textContent = 'Reset'; delete b.dataset.armed; }, 3000);
  };
  $('b-reveal').onclick = () => act('reveal_all');
  $('keypad').onclick = (e) => { const b = e.target.closest('button'); if (b) act('guess', { letter: b.dataset.l }); };
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (/^[a-zñ]$/i.test(e.key)) act('guess', { letter: e.key });
  });

  $('b-addplayer').onclick = async () => { if (await act('add_player', { name: $('newname').value })) $('newname').value = ''; };
  $('newname').onkeydown = (e) => { if (e.key === 'Enter') $('b-addplayer').click(); };
  $('b-newgame').onclick = () => {
    const b = $('b-newgame');
    if (b.dataset.armed) { delete b.dataset.armed; b.textContent = 'New game'; act('new_game'); return; }
    b.dataset.armed = 1; b.textContent = 'Delete all players? Click again';
    setTimeout(() => { b.textContent = 'New game'; delete b.dataset.armed; }, 3000);
  };
  $('b-resetscores').onclick = () => act('reset_scores');
  $('players').onchange = (e) => {
    const row = e.target.closest('.prow'); if (!row) return;
    const i = +row.dataset.i;
    if (e.target.classList.contains('pn')) act('rename_player', { index: i, name: e.target.value });
    else if (e.target.classList.contains('pr')) act('set_score', { index: i, round: +e.target.value || 0 });
    else if (e.target.classList.contains('pt')) act('set_score', { index: i, total: +e.target.value || 0 });
  };
  $('players').onclick = (e) => {
    const row = e.target.closest('.prow'); if (!row) return;
    if (e.target.classList.contains('turn')) act('set_turn', { index: +row.dataset.i });
    if (e.target.classList.contains('del')) act('remove_player', { index: +row.dataset.i });
  };

  // puzzles
  $('b-bulk').onclick = async () => {
    const r = await call('/api/puzzles/bulk', 'POST', { text: $('bulk').value, lang: $('bulklang').value });
    if (!r) return;
    $('bulkres').textContent = r.errors.join('\n');
    if (r.added) { $('bulk').value = ''; toast(`Added ${r.added} puzzle${r.added > 1 ? 's' : ''}`); $('toast').style.background = 'var(--go)'; setTimeout(() => ($('toast').style.background = ''), 3200); }
  };
  $('importfile').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    let text = await f.text();
    try {
      const j = JSON.parse(text);
      const list = Array.isArray(j) ? j : j.puzzles || [];
      text = list.map((x) => [x.category || 'Phrase', x.phrase, x.hint || '', x.lang || ''].join(' | ')).join('\n');
    } catch (_) { /* plain text */ }
    $('bulk').value = text; e.target.value = '';
    $('b-bulk').click();
  };
  $('b-export').onclick = async () => {
    const r = await call('/api/puzzles/export', 'GET'); if (!r) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([r.text], { type: 'text/plain' }));
    a.download = 'puzzles.txt'; a.click();
  };
  $('b-resetused').onclick = () => call('/api/puzzles/reset_used', 'POST');
  $('b-delall').onclick = () => {
    if ($('b-delall').dataset.armed) { call('/api/puzzles/delete_all', 'POST'); $('b-delall').textContent = 'Delete all'; delete $('b-delall').dataset.armed; }
    else { $('b-delall').dataset.armed = 1; $('b-delall').textContent = 'Click again to confirm'; setTimeout(() => { $('b-delall').textContent = 'Delete all'; delete $('b-delall').dataset.armed; }, 3000); }
  };
  $('puzzles').onchange = (e) => {
    const row = e.target.closest('.pz'); if (!row) return;
    const id = row.dataset.id, c = e.target.classList;
    const field = c.contains('used') ? ['used', e.target.checked] : c.contains('cat') ? ['category', e.target.value]
      : c.contains('phr') ? ['phrase', e.target.value] : c.contains('hnt') ? ['hint', e.target.value]
      : c.contains('lng') ? ['lang', e.target.value] : null;
    if (field) call(`/api/puzzles/${id}`, 'PUT', { [field[0]]: field[1] }).then((r) => { if (!r) render(); });
  };
  $('puzzles').onclick = (e) => {
    const row = e.target.closest('.pz'); if (!row) return;
    if (e.target.classList.contains('play')) act('new_puzzle', { id: row.dataset.id });
    if (e.target.classList.contains('rm')) call(`/api/puzzles/${row.dataset.id}`, 'DELETE');
  };

  // settings
  $('volume').oninput = () => act('set_settings', { volume: +$('volume').value });
  $('turntimer').onchange = () => act('set_settings', { turn_timer: $('turntimer').value === '' ? 20 : +$('turntimer').value });
  $('muted').onchange = () => act('set_settings', { muted: $('muted').checked });
  $('b-sfx').onclick = () => act('sfx', { name: $('sfxsel').value });

  // preview scaling
  function fitPreview() { const p = $('preview'); p.firstElementChild.style.transform = `scale(${p.clientWidth / 720})`; }
  addEventListener('resize', fitPreview); fitPreview();

  // countdown readout next to the status (the display page shows the bar and plays the chime)
  setInterval(() => {
    const el = $('timerline');
    if (timerFrozen) {
      el.textContent = frozenLeft === null ? '⏸ Timer paused (sidebar)' : `⏸ Timer paused - ${Math.ceil(Math.min(frozenLeft, timerSecs))}s left`;
      el.className = 'low';
      return;
    }
    if (timerEnd === null) { el.textContent = timerPaused ? '⏱ Timer paused - nobody has acted. Do anything to resume.' : ''; el.className = timerPaused ? 'low' : ''; return; }
    const left = (timerEnd - Date.now()) / 1000;
    if (left <= 0) { el.textContent = "⏱ Time's up"; el.className = 'out'; return; }
    el.textContent = '⏱ ' + Math.ceil(Math.min(left, timerSecs)) + 's';
    el.className = left <= timerSecs * 0.3 ? 'low' : '';
  }, 200);

  connect();
})();
