/* Synthesized sound effects (WebAudio) - no audio files needed. */
const SFX = (() => {
  const AC = window.AudioContext || window.webkitAudioContext;
  const ctx = new AC();
  const master = ctx.createGain();
  master.connect(ctx.destination);
  let lastTick = 0;

  function setVolume(v, muted) { master.gain.value = muted ? 0 : v; }
  const t = () => ctx.currentTime;

  function tone(freq, at, dur, type = 'sine', gain = 0.25, freqEnd = null, dest = master) {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, at);
    if (freqEnd) o.frequency.exponentialRampToValueAtTime(freqEnd, at + dur);
    g.gain.setValueAtTime(0.0001, at);
    g.gain.exponentialRampToValueAtTime(gain, at + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
    o.connect(g).connect(dest);
    o.start(at);
    o.stop(at + dur + 0.05);
  }

  const S = {
    ctx, setVolume,
    // wheel flapper click
    tick() {
      const n = t();
      if (n - lastTick < 0.03) return;
      lastTick = n;
      tone(1500, n, 0.035, 'square', 0.12, 700);
    },
    // correct letter
    ding() {
      const n = t();
      tone(1318.5, n, 0.9, 'sine', 0.35);
      tone(2637, n, 0.5, 'sine', 0.12);
      tone(3951, n, 0.25, 'sine', 0.05);
    },
    buzz() {
      const n = t();
      tone(110, n, 0.9, 'sawtooth', 0.3);
      tone(117, n, 0.9, 'square', 0.18);
    },
    bankrupt() {
      const n = t();
      const lp = ctx.createBiquadFilter();
      lp.type = 'lowpass'; lp.frequency.value = 900;
      lp.connect(master);
      [[233, 0, 0.4], [220, 0.45, 0.4], [208, 0.9, 0.4], [196, 1.35, 1.3]].forEach(([f, d, len]) => {
        tone(f, n + d, len, 'sawtooth', 0.35, f * 0.93, lp);
        tone(f * 2, n + d, len, 'square', 0.08, f * 1.86, lp);
      });
    },
    loseTurn() {
      const n = t();
      tone(392, n, 0.35, 'triangle', 0.3, 370);
      tone(294, n + 0.35, 0.35, 'triangle', 0.3, 270);
      tone(196, n + 0.7, 0.7, 'triangle', 0.3, 170);
    },
    vowel() {
      const n = t();
      tone(1568, n, 0.12, 'triangle', 0.25);
      tone(2093, n + 0.1, 0.6, 'triangle', 0.25);
      tone(4186, n + 0.1, 0.3, 'sine', 0.06);
    },
    freePlay() {
      const n = t();
      [784, 988, 1175, 1568, 1976, 2349].forEach((f, i) => tone(f, n + i * 0.07, 0.5, 'sine', 0.2));
    },
    // soft descending two-note chime: noticeable, but not a harsh buzzer
    timeUp() {
      const n = t();
      tone(659, n, 0.28, 'sine', 0.22);
      tone(494, n + 0.2, 0.55, 'sine', 0.2);
    },
    // playful rising run for a fun space (karaoke / donation / recess / truth)
    fun() {
      const n = t();
      [523, 659, 784, 1047, 1319, 1568].forEach((f, i) => {
        tone(f, n + i * 0.08, 0.32, 'triangle', 0.22);
        tone(f * 2, n + i * 0.08, 0.2, 'sine', 0.06);
      });
      tone(1568, n + 0.5, 0.7, 'sine', 0.2);
    },
    newPuzzle() {
      const n = t();
      [523, 587, 659, 784, 880, 988, 1175, 1319].forEach((f, i) => tone(f, n + i * 0.075, 0.25, 'square', 0.1));
    },
    solve() {
      const n = t();
      [523, 659, 784, 1047].forEach((f, i) => {
        tone(f, n + i * 0.14, 0.3, 'square', 0.14);
        tone(f / 2, n + i * 0.14, 0.3, 'triangle', 0.18);
      });
      [523, 659, 784, 1047].forEach((f) => {
        tone(f, n + 0.65, 1.6, 'square', 0.09);
        tone(f / 2, n + 0.65, 1.6, 'triangle', 0.12);
      });
      for (let i = 0; i < 14; i++) tone(1568 + Math.random() * 1500, n + 0.7 + i * 0.09, 0.3, 'sine', 0.06);
    },
    play(name) {
      const f = { ding: 'ding', buzz: 'buzz', bankrupt: 'bankrupt', lose: 'loseTurn', vowel: 'vowel',
                  free: 'freePlay', puzzle: 'newPuzzle', solve: 'solve', tick: 'tick', timeup: 'timeUp', fun: 'fun' }[name];
      if (f) S[f]();
    },
  };
  return S;
})();
