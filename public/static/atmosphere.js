/* ============================================================
 * 圣诞树氛围层：飘雪 + 八音盒
 * 原生 ES module，无依赖、无外部资源、无网络请求。
 * ============================================================ */

const TAU = Math.PI * 2;
const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const rand = (lo, hi) => lo + Math.random() * (hi - lo);

/* ------------------------------------------------------------
 * 飘雪
 * ------------------------------------------------------------ */

let activeSnow = null;

/**
 * 在铺满视口的透明 canvas 上绘制安静的夜雪。
 * @param {HTMLCanvasElement} canvas
 * @returns {() => void} 停止并清理
 */
export function startSnow(canvas) {
  if (!canvas || typeof canvas.getContext !== "function") return () => {};
  if (activeSnow && activeSnow.canvas === canvas) return activeSnow.stop;
  if (activeSnow) activeSnow.stop();

  const controller = createSnow(canvas);
  if (!controller) return () => {};
  activeSnow = controller;
  return controller.stop;
}

function createSnow(canvas) {
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) return null;

  const sprite = createFlakeSprite();
  const reduceQuery =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-reduced-motion: reduce)")
      : null;

  let width = 0;
  let height = 0;
  let dpr = 1;
  let flakes = [];
  let raf = 0;
  let lastTime = 0;
  let running = false;
  let reduced = !!(reduceQuery && reduceQuery.matches);
  let stopped = false;
  let observer = null;

  function createFlakeSprite() {
    const size = 64;
    let surface;
    try {
      surface =
        typeof OffscreenCanvas === "function"
          ? new OffscreenCanvas(size, size)
          : document.createElement("canvas");
    } catch (err) {
      surface = document.createElement("canvas");
    }
    if (surface.width !== size) {
      surface.width = size;
      surface.height = size;
    }
    const paint = surface.getContext("2d");
    if (!paint) return surface;
    const grad = paint.createRadialGradient(32, 32, 0, 32, 32, 31);
    grad.addColorStop(0, "rgba(255, 255, 255, 0.95)");
    grad.addColorStop(0.36, "rgba(244, 250, 255, 0.72)");
    grad.addColorStop(0.66, "rgba(226, 240, 255, 0.24)");
    grad.addColorStop(1, "rgba(220, 236, 255, 0)");
    paint.fillStyle = grad;
    paint.beginPath();
    paint.arc(32, 32, 31, 0, TAU);
    paint.fill();
    return surface;
  }

  function makeFlake(initial) {
    const roll = Math.random();
    let size;
    let alpha;
    let speed;
    let depth;
    let soft = false;

    if (roll < 0.36) {
      size = rand(1.6, 2.6);
      alpha = rand(0.28, 0.46);
      speed = rand(7, 12);
      depth = 0.35;
    } else if (roll < 0.72) {
      size = rand(2.6, 4);
      alpha = rand(0.4, 0.62);
      speed = rand(11, 18);
      depth = 0.6;
    } else if (roll < 0.92) {
      size = rand(3.2, 5);
      alpha = rand(0.35, 0.55);
      speed = rand(17, 25);
      depth = 0.8;
      soft = true;
    } else {
      size = rand(6, 9.5);
      alpha = rand(0.18, 0.32);
      speed = rand(24, 34);
      depth = 1;
      soft = true;
    }

    return {
      size,
      alpha,
      soft,
      depth,
      x: rand(0, width || 1),
      y: initial ? rand(0, height || 1) : -size * 2 - rand(0, 60),
      vy: speed,
      drift: rand(-2.5, 2.5),
      sway: rand(2.5, 6),
      swaySpeed: rand(0.25, 0.8),
      phase: rand(0, TAU)
    };
  }

  function targetCount() {
    return clamp(Math.round((width * height) / 15000), 14, 64);
  }

  function layout() {
    if (stopped) return;
    const cssW = Math.max(1, Math.round(canvas.clientWidth || window.innerWidth || 360));
    const cssH = Math.max(1, Math.round(canvas.clientHeight || window.innerHeight || 640));
    const wantDpr = Math.min(window.devicePixelRatio || 1, 2);
    const budget = Math.sqrt(4200000 / Math.max(1, cssW * cssH));
    const nextDpr = Math.max(1, Math.min(wantDpr, budget));
    if (cssW === width && cssH === height && nextDpr === dpr) return;

    const scaleX = width ? cssW / width : 1;
    const scaleY = height ? cssH / height : 1;
    width = cssW;
    height = cssH;
    dpr = nextDpr;

    canvas.width = Math.max(1, Math.round(width * dpr));
    canvas.height = Math.max(1, Math.round(height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.imageSmoothingEnabled = true;

    for (let i = 0; i < flakes.length; i++) {
      flakes[i].x *= scaleX;
      flakes[i].y *= scaleY;
    }

    const target = targetCount();
    while (flakes.length < target) flakes.push(makeFlake(true));
    if (flakes.length > target) flakes.length = target;

    if (!running) drawFrame(performance.now());
  }

  function stopLoop() {
    running = false;
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    lastTime = 0;
  }

  function startLoop() {
    if (running || stopped || reduced || document.hidden) return;
    running = true;
    lastTime = 0;
    raf = requestAnimationFrame(tick);
  }

  function tick(now) {
    if (!running) return;
    if (!lastTime) lastTime = now;
    let dt = (now - lastTime) / 1000;
    lastTime = now;
    if (dt > 0.05) dt = 0.05;
    if (dt < 0) dt = 0;

    const t = now / 1000;
    const wind = 6 + 4.5 * Math.sin(t * 0.09) + 2.5 * Math.sin(t * 0.21 + 2.2);

    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      f.x +=
        (f.drift +
          wind * f.depth * 0.45 +
          Math.sin(t * f.swaySpeed * 1.6 + f.phase) * f.sway) *
        dt;
      f.y += f.vy * dt;

      const margin = f.size * 2 + 12;
      if (f.y - f.size * 2 > height) {
        f.y = -f.size * 2 - rand(0, 80);
        f.x = rand(0, width);
      } else if (f.x < -margin) {
        f.x = width + margin;
      } else if (f.x > width + margin) {
        f.x = -margin;
      }
    }

    drawFrame(now);
    raf = requestAnimationFrame(tick);
  }

  function drawFrame(now) {
    ctx.clearRect(0, 0, width + 1, height + 1);
    ctx.fillStyle = "#f3f8ff";
    const t = now || 0;

    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      const breathe = 0.92 + 0.08 * Math.sin(t * 0.0004 + f.phase);
      ctx.globalAlpha = clamp(f.alpha * breathe, 0, 1);
      if (f.soft) {
        const size = f.size * 2.1;
        ctx.drawImage(sprite, f.x - size / 2, f.y - size / 2, size, size);
      } else {
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.size / 2, 0, TAU);
        ctx.fill();
      }
    }

    ctx.globalAlpha = 1;
  }

  function onVisibilityChange() {
    if (stopped) return;
    if (document.hidden) {
      stopLoop();
    } else if (reduced) {
      drawFrame(performance.now());
    } else {
      startLoop();
    }
  }

  function onReduceChange() {
    if (stopped) return;
    reduced = !!(reduceQuery && reduceQuery.matches);
    if (reduced) {
      stopLoop();
      drawFrame(performance.now());
    } else {
      startLoop();
    }
  }

  function onResize() {
    layout();
  }

  function stop() {
    if (stopped) return;
    stopped = true;
    stopLoop();
    window.removeEventListener("resize", onResize);
    document.removeEventListener("visibilitychange", onVisibilityChange);
    if (reduceQuery) {
      if (typeof reduceQuery.removeEventListener === "function") {
        reduceQuery.removeEventListener("change", onReduceChange);
      } else if (typeof reduceQuery.removeListener === "function") {
        reduceQuery.removeListener(onReduceChange);
      }
    }
    if (observer) {
      observer.disconnect();
      observer = null;
    }
    ctx.clearRect(0, 0, width + 1, height + 1);
    if (activeSnow === api) activeSnow = null;
  }

  const api = { canvas, stop };

  layout();
  if (!reduced) startLoop();

  window.addEventListener("resize", onResize, { passive: true });
  document.addEventListener("visibilitychange", onVisibilityChange, { passive: true });
  if (reduceQuery) {
    if (typeof reduceQuery.addEventListener === "function") {
      reduceQuery.addEventListener("change", onReduceChange);
    } else if (typeof reduceQuery.addListener === "function") {
      reduceQuery.addListener(onReduceChange);
    }
  }
  if (typeof ResizeObserver === "function") {
    observer = new ResizeObserver(onResize);
    observer.observe(canvas);
  }

  return api;
}

/* ------------------------------------------------------------
 * 八音盒
 * ------------------------------------------------------------ */

const MUSIC_LEVEL = 0.48;
const MUSIC_TEMPO = 78;
const STEP_SECONDS = 60 / MUSIC_TEMPO / 2;
const STEPS_PER_BAR = 6;

// D 大调，3/4 拍。低音沿 D、C♯、B、A 走，内声部尽量就近换音。
const CHORDS = {
  D:   [50, 57, 62, 66],
  ACs: [49, 57, 61, 64],
  Bm:  [47, 54, 59, 62],
  Fsm: [45, 54, 61, 66], // F♯m/A
  G:   [43, 55, 59, 62],
  DFs: [42, 54, 57, 62],
  Em7: [40, 55, 59, 62],
  A7:  [45, 55, 61, 64],
  DA:  [45, 54, 62, 66],
};

// 每行一小节，和弦后是六个八分音符位置，0 表示让上一音自然衰减。
const SCORE = [
  // 从 F♯、E、D 的附点短句出发，先停在属和弦。
  ['D',   78, 0,  0, 76, 74,  0],
  ['ACs', 73, 0,  0,  0, 69,  0],
  ['Bm',  71, 0, 74,  0, 78, 76],
  ['Fsm', 73, 0,  0,  0, 69,  0],
  ['G',   71, 0, 74,  0, 79,  0],
  ['DFs', 78, 0,  0, 76, 74,  0],
  ['Em7', 76, 0, 74,  0, 71,  0],
  ['A7',  73, 0,  0,  0, 74, 76],

  // 同一个开头，第二次向上展开，再落回主音。
  ['D',   78, 0,  0, 76, 74,  0],
  ['ACs', 76, 0,  0,  0, 69,  0],
  ['Bm',  71, 0, 74, 78, 81,  0],
  ['Fsm', 81, 0,  0,  0, 78,  0],
  ['G',   79, 0,  0, 78, 76,  0],
  ['DFs', 78, 0, 74,  0, 71,  0],
  ['A7',  73, 0,  0, 71, 73,  0],
  ['D',   74, 0,  0,  0,  0,  0],

  // 过桥：高声部问，两小节后由低声部回应。
  ['D',   81, 0,  0, 79, 78,  0],
  ['G',   83, 0,  0, 81, 79,  0],
  ['DFs', 81, 0, 78,  0, 74,  0],
  ['Em7', 76, 0,  0,  0, 74,  0],
  ['Bm',  71, 0,  0, 73, 74,  0],
  ['G',   79, 0,  0, 78, 76,  0],
  ['Em7', 74, 0, 76,  0, 79,  0],
  ['A7',  76, 0,  0,  0, 74, 76],

  // 再现。最后一小节留给余音，不在循环边界补一个强拍。
  ['D',   78, 0,  0, 76, 74,  0],
  ['ACs', 73, 0,  0, 71, 69,  0],
  ['Bm',  71, 0, 74, 78, 81,  0],
  ['Fsm', 81, 0,  0, 79, 78,  0],
  ['G',   79, 0, 83,  0, 81, 79],
  ['DA',  78, 0, 81,  0, 74,  0],
  ['A7',  76, 0,  0, 74, 73,  0],
  ['D',   74, 0,  0,  0,  0,  0],
];

let audio = null;
let master = null;
let echoSend = null;
let musicOn = false;
let musicToken = 0;
let schedulerTimer = 0;
let stopTimer = 0;
let pauseTimer = 0;
let nextStepTime = 0;
let step = 0;
let noiseBuffer = null;
let score = null;
let visibilityHooked = false;
const liveVoices = new Set();

const midiToFreq = (midi) => 440 * Math.pow(2, (midi - 69) / 12);

function buildScore() {
  const steps = Array.from({ length: SCORE.length * STEPS_PER_BAR }, () => []);
  SCORE.forEach(([chord, ...notes], bar) => {
    const offset = bar * STEPS_PER_BAR;
    const [bass, low, middle, high] = CHORDS[chord];
    const ending = bar === 15 || bar === SCORE.length - 1;
    steps[offset].push({ midi: bass, gain: 0.105, decay: 2.8 });
    steps[offset + 2].push({ midi: low, gain: 0.052, decay: 1.9 });
    if (!ending) {
      steps[offset + 3].push({ midi: middle, gain: 0.033, decay: 1.5 });
      steps[offset + 4].push({ midi: high, gain: 0.044, decay: 1.7 });
    } else {
      steps[offset + 2].push({ midi: high, gain: 0.044, decay: 2.6 });
    }
    // 按下一个音的距离收短经过音，弱拍和高音不抢旋律重心。
    let next = STEPS_PER_BAR;
    for (let i = notes.length - 1; i >= 0; i--) {
      const midi = notes[i];
      if (!midi) continue;
      const accent = i === 0 ? 0.17 : i % 2 ? 0.103 : 0.14;
      const gain = accent * (1 - Math.max(0, midi - 76) * 0.026);
      const decay = Math.min(3.6, 0.78 + (next - i) * STEP_SECONDS * 1.4);
      steps[offset + i].push({ midi, gain, decay });
      next = i;
    }
  });
  return steps;
}

function ensureAudio() {
  if (audio) return true;

  const AudioCtor =
    typeof window.AudioContext === "function"
      ? window.AudioContext
      : window.webkitAudioContext;
  if (!AudioCtor) return false;

  try {
    audio = new AudioCtor({ latencyHint: "interactive" });
  } catch (err) {
    try {
      audio = new AudioCtor();
    } catch (err2) {
      audio = null;
      return false;
    }
  }

  master = audio.createGain();
  master.gain.value = 0;

  const warm = audio.createBiquadFilter();
  warm.type = "lowpass";
  warm.frequency.value = 8200;
  warm.Q.value = 0.4;

  const compressor = audio.createDynamicsCompressor();
  compressor.threshold.value = -18;
  compressor.knee.value = 16;
  compressor.ratio.value = 3;
  compressor.attack.value = 0.005;
  compressor.release.value = 0.25;

  master.connect(warm);
  warm.connect(compressor);
  compressor.connect(audio.destination);

  // 一小段回声让声音有空气感，不依赖任何音频文件
  const echo = audio.createDelay(0.8);
  echo.delayTime.value = 0.27;
  const feedback = audio.createGain();
  feedback.gain.value = 0.24;
  const damp = audio.createBiquadFilter();
  damp.type = "lowpass";
  damp.frequency.value = 2400;
  const wet = audio.createGain();
  wet.gain.value = 0.17;

  echo.connect(damp);
  damp.connect(feedback);
  feedback.connect(echo);
  echo.connect(wet);
  wet.connect(master);

  echoSend = audio.createGain();
  echoSend.gain.value = 0.35;
  echoSend.connect(echo);

  if (!visibilityHooked && typeof document !== "undefined") {
    document.addEventListener("visibilitychange", handleVisibility);
    visibilityHooked = true;
  }

  return true;
}

function rampMaster(target, seconds) {
  if (!audio || !master) return;
  const now = audio.currentTime;
  const gain = master.gain;
  if (typeof gain.cancelAndHoldAtTime === "function") {
    gain.cancelAndHoldAtTime(now);
  } else {
    gain.cancelScheduledValues(now);
    gain.setValueAtTime(gain.value, now);
  }
  gain.linearRampToValueAtTime(target, now + Math.max(0.02, seconds));
}

function playNote(midi, when, gain, decay) {
  if (!audio || !master) return;
  const freq = midiToFreq(midi);
  const env = audio.createGain();
  env.gain.setValueAtTime(0.0001, when);
  env.gain.exponentialRampToValueAtTime(Math.max(0.0002, gain), when + 0.006);
  env.gain.exponentialRampToValueAtTime(0.0001, when + decay);
  env.connect(master);
  env.connect(echoSend);

  const partials = [
    [1, 1, 1],
    [2.01, 0.22, 0.55],
    [3.99, 0.06, 0.22]
  ];

  for (let i = 0; i < partials.length; i++) {
    const ratio = partials[i][0];
    const amp = partials[i][1];
    const life = partials[i][2];
    const osc = audio.createOscillator();
    osc.type = "sine";
    osc.frequency.value = freq * ratio;

    const level = audio.createGain();
    if (ratio === 1) {
      level.gain.value = amp;
    } else {
      level.gain.setValueAtTime(amp, when);
      level.gain.exponentialRampToValueAtTime(
        0.0001,
        when + Math.max(0.05, decay * life)
      );
    }

    const voice = { osc, start: when };
    liveVoices.add(voice);
    osc.onended = () => {
      liveVoices.delete(voice);
      try {
        level.disconnect();
      } catch (err) {}
      if (i === 0) {
        try {
          env.disconnect();
        } catch (err) {}
      }
    };

    osc.connect(level);
    level.connect(env);
    osc.start(when);
    osc.stop(when + decay + 0.05);
  }
}

function playBell(freq, when, gain, decay, bright) {
  if (!audio || !master) return;
  const env = audio.createGain();
  env.gain.setValueAtTime(0.0001, when);
  env.gain.exponentialRampToValueAtTime(Math.max(0.0002, gain), when + 0.004);
  env.gain.exponentialRampToValueAtTime(0.0001, when + decay);
  env.connect(master);
  env.connect(echoSend);

  const partials = bright
    ? [
        [1, 1, 1],
        [2.01, 0.3, 0.55],
        [4.02, 0.1, 0.24]
      ]
    : [
        [1, 1, 1],
        [2.01, 0.16, 0.5]
      ];

  for (let i = 0; i < partials.length; i++) {
    const ratio = partials[i][0];
    const amp = partials[i][1];
    const life = partials[i][2];
    const osc = audio.createOscillator();
    osc.type = "sine";
    osc.frequency.value = freq * ratio;

    const level = audio.createGain();
    if (ratio === 1) {
      level.gain.value = amp;
    } else {
      level.gain.setValueAtTime(amp, when);
      level.gain.exponentialRampToValueAtTime(
        0.0001,
        when + Math.max(0.04, decay * life)
      );
    }

    const voice = { osc, start: when };
    liveVoices.add(voice);
    osc.onended = () => {
      liveVoices.delete(voice);
      try {
        level.disconnect();
      } catch (err) {}
      if (i === 0) {
        try {
          env.disconnect();
        } catch (err) {}
      }
    };

    osc.connect(level);
    level.connect(env);
    osc.start(when);
    osc.stop(when + decay + 0.05);
  }
}

function cancelPendingVoices() {
  if (!audio) return;
  const now = audio.currentTime;
  liveVoices.forEach((voice) => {
    if (voice.start > now + 0.02) {
      try {
        voice.osc.stop(now);
      } catch (err) {}
    }
  });
}

function stopAllVoices() {
  if (!audio) return;
  const now = audio.currentTime;
  liveVoices.forEach((voice) => {
    try {
      voice.osc.stop(now);
    } catch (err) {}
  });
}

function getNoiseBuffer() {
  if (noiseBuffer) return noiseBuffer;
  const length = Math.floor(audio.sampleRate * 0.6);
  noiseBuffer = audio.createBuffer(1, length, audio.sampleRate);
  const data = noiseBuffer.getChannelData(0);
  for (let i = 0; i < length; i++) data[i] = Math.random() * 2 - 1;
  return noiseBuffer;
}

function paperSwish(when, gain, fromFreq, toFreq, duration, offset) {
  const source = audio.createBufferSource();
  source.buffer = getNoiseBuffer();

  const filter = audio.createBiquadFilter();
  filter.type = "bandpass";
  filter.Q.value = 0.9;
  filter.frequency.setValueAtTime(fromFreq, when);
  filter.frequency.exponentialRampToValueAtTime(toFreq, when + duration);

  const env = audio.createGain();
  env.gain.setValueAtTime(0.0001, when);
  env.gain.exponentialRampToValueAtTime(gain, when + 0.012);
  env.gain.exponentialRampToValueAtTime(0.0001, when + duration);

  source.connect(filter);
  filter.connect(env);
  env.connect(master);
  env.connect(echoSend);

  source.onended = () => {
    try {
      filter.disconnect();
      env.disconnect();
    } catch (err) {}
  };
  source.start(when, offset, duration + 0.05);
}

function playPaper(when) {
  paperSwish(when, 0.09, 1800, 3200, 0.18, 0.04);
  paperSwish(when + 0.085, 0.05, 1200, 2600, 0.14, 0.16);

  const source = audio.createBufferSource();
  source.buffer = getNoiseBuffer();
  const filter = audio.createBiquadFilter();
  filter.type = "lowpass";
  filter.frequency.value = 900;
  const env = audio.createGain();
  env.gain.setValueAtTime(0.0001, when + 0.05);
  env.gain.exponentialRampToValueAtTime(0.045, when + 0.06);
  env.gain.exponentialRampToValueAtTime(0.0001, when + 0.1);
  source.connect(filter);
  filter.connect(env);
  env.connect(master);
  source.onended = () => {
    try {
      filter.disconnect();
      env.disconnect();
    } catch (err) {}
  };
  source.start(when + 0.05, 0.3, 0.08);
}

function schedulerTick() {
  schedulerTimer = 0;
  if (!musicOn || !audio || audio.state !== "running" || document.hidden) return;

  if (!score) score = buildScore();

  const now = audio.currentTime;
  if (nextStepTime < now - 0.1) nextStepTime = now + 0.05;
  const horizon = now + 0.3;
  let guard = 0;

  while (nextStepTime < horizon && guard < 64) {
    const events = score[step];
    for (let i = 0; i < events.length; i++) {
      playNote(events[i].midi, nextStepTime, events[i].gain, events[i].decay);
    }
    nextStepTime += STEP_SECONDS;
    step = (step + 1) % score.length;
    guard += 1;
  }

  schedulerTimer = setTimeout(schedulerTick, 60);
}

function startScheduler() {
  if (schedulerTimer || !audio) return;
  schedulerTimer = setTimeout(schedulerTick, 20);
}

function stopScheduler() {
  clearTimeout(schedulerTimer);
  schedulerTimer = 0;
}

function handleVisibility() {
  if (!audio) return;

  if (document.hidden) {
    if (!musicOn) return;
    stopScheduler();
    clearTimeout(pauseTimer);
    rampMaster(0, 0.12);
    pauseTimer = setTimeout(() => {
      pauseTimer = 0;
      if (document.hidden && musicOn && audio && audio.state === "running") {
        stopAllVoices();
        audio.suspend().catch(() => {});
      }
    }, 180);
    return;
  }

  if (!musicOn) return;
  clearTimeout(pauseTimer);
  if (audio.state === "running") {
    cancelPendingVoices();
    nextStepTime = audio.currentTime + 0.2;
    rampMaster(MUSIC_LEVEL, 0.5);
    startScheduler();
  } else {
    audio.resume()
      .then(() => {
        if (!musicOn || document.hidden) return;
        cancelPendingVoices();
        nextStepTime = audio.currentTime + 0.2;
        rampMaster(MUSIC_LEVEL, 0.5);
        startScheduler();
      })
      .catch(() => {});
  }
}

/**
 * 打开或关闭音乐。浏览器限制自动播放时，在首次用户操作中再次调用。
 * @param {boolean} on
 * @returns {Promise<boolean>} 实际是否处于播放状态
 */
export function setMusic(on) {
  const token = ++musicToken;

  if (!on) {
    musicOn = false;
    stopScheduler();
    clearTimeout(pauseTimer);
    pauseTimer = 0;
    if (audio) {
      rampMaster(0, 0.25);
      clearTimeout(stopTimer);
      stopTimer = setTimeout(() => {
        stopTimer = 0;
        if (!musicOn && audio && audio.state === "running") {
          stopAllVoices();
          audio.suspend().catch(() => {});
        }
      }, 340);
    }
    return Promise.resolve(false);
  }

  if (document.hidden) return Promise.resolve(false);
  if (!ensureAudio()) return Promise.resolve(false);

  clearTimeout(stopTimer);
  clearTimeout(pauseTimer);

  return audio
    .resume()
    .then(() => {
      if (token !== musicToken) return false;
      if (document.hidden || audio.state !== "running") return false;

      if (!musicOn) {
        cancelPendingVoices();
        musicOn = true;
        step = 0;
        nextStepTime = audio.currentTime + 0.22;
        startScheduler();
        rampMaster(MUSIC_LEVEL, 0.8);
      } else if (!schedulerTimer) {
        cancelPendingVoices();
        nextStepTime = audio.currentTime + 0.22;
        startScheduler();
        rampMaster(MUSIC_LEVEL, 0.4);
      }
      return true;
    })
    .catch(() => false);
}

/**
 * 播放一次短音效，仅在音乐开启时有效。
 * @param {"wish"|"like"|"photo"|"finale"} type
 */
export function chime(type) {
  if (!musicOn || !audio || !master) return;
  if (audio.state !== "running" || document.hidden) return;

  const when = audio.currentTime + 0.015;

  if (type === "wish") {
    playBell(1318.51, when, 0.16, 1.5, true);
    playBell(1975.53, when + 0.045, 0.05, 1.1, true);
  } else if (type === "like") {
    playBell(2093.0, when, 0.075, 0.42, false);
    playBell(2637.02, when + 0.06, 0.035, 0.3, false);
  } else if (type === "photo") {
    playPaper(when);
  } else if (type === "finale") {
    const run = [74, 78, 81, 86, 90];
    for (let i = 0; i < run.length; i++) {
      playBell(midiToFreq(run[i]), when + i * 0.085, 0.11 + i * 0.008, 1.8, true);
    }
    const chord = [86, 90, 93];
    for (let i = 0; i < chord.length; i++) {
      playBell(midiToFreq(chord[i]), when + 0.52, 0.05, 2.6, true);
    }
  }
}
