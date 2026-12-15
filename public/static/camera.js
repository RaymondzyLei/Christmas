const MIN = 1.35, MAX = 5.5, SLOP = 8;
const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));

export function createCamera({ scene, tree, onChange }) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const pointers = new Map();
  const cur = { s: 1, tx: 0, ty: 0 };
  const goal = { ...cur };
  let base, view, origin, active = false, anim = 0, drag = null, pinch = null, blockClick = 0;

  function measure() {
    const box = tree.getBoundingClientRect();
    view = scene.getBoundingClientRect();
    const width = box.width / cur.s, height = box.height / cur.s;
    // The tree scales about its centre. Recover untransformed bounds without a layout write.
    origin = { x: box.left + box.width / 2 - cur.tx, y: box.top + box.height / 2 - cur.ty };
    base = { left: origin.x - width/2, right: origin.x + width/2, top: origin.y - height/2,
      bottom: origin.y + height/2, width, height };
  }

  const center = () => ({ x: view.left + view.width / 2, y: view.top + view.height / 2 });
  const scaleTo = (v, fallback = MIN) => Number.isFinite(+v) ? clamp(+v, MIN, MAX) : fallback;
  const modal = () => document.querySelector('dialog[open]');
  const fromScreen = (state, x, y) => ({
    x: origin.x + (x - origin.x - state.tx) / state.s,
    y: origin.y + (y - origin.y - state.ty) / state.s,
  });

  function settle(s, tx, ty) {
    const kx = (1 - s) * origin.x, ky = (1 - s) * origin.y;
    const ex = Math.min(view.width, s * base.width) / 2, ey = Math.min(view.height, s * base.height) / 2;
    return {
      s,
      tx: clamp(tx, view.left + ex - s * base.right - kx, view.right - ex - s * base.left - kx),
      ty: clamp(ty, view.top + ey - s * base.bottom - ky, view.bottom - ey - s * base.top - ky),
    };
  }

  const apply = () => { tree.style.transform = `translate(${cur.tx}px, ${cur.ty}px) scale(${cur.s})`; };
  const finish = () => { if (!active && goal.s === 1 && goal.tx === 0 && goal.ty === 0) tree.style.transform = ''; };
  const stop = () => { if (anim) cancelAnimationFrame(anim); anim = 0; };
  const notify = () => onChange?.(active, goal.s);

  function animate(duration) {
    stop();
    if (reduced.matches) {
      Object.assign(cur, goal);
      apply();
      finish();
      return;
    }
    const from = { ...cur }, to = { ...goal }, start = performance.now();
    const step = now => {
      const t = Math.min(1, (now - start) / duration), k = 1 - (1 - t) ** 3;
      cur.s = from.s + (to.s - from.s) * k;
      cur.tx = from.tx + (to.tx - from.tx) * k;
      cur.ty = from.ty + (to.ty - from.ty) * k;
      apply();
      if (t < 1) anim = requestAnimationFrame(step);
      else { anim = 0; finish(); }
    };
    anim = requestAnimationFrame(step);
  }

  function setView(s, tx, ty, duration = 0) {
    const p = settle(scaleTo(s), tx, ty);
    Object.assign(goal, p);
    if (duration) animate(duration);
    else { stop(); Object.assign(cur, p); apply(); finish(); }
  }

  function zoomAt(state, anchorX, anchorY, s, targetX = anchorX, targetY = anchorY) {
    s = scaleTo(s, state.s);
    const q = fromScreen(state, anchorX, anchorY), before = goal.s;
    setView(s, targetX - origin.x - s * (q.x - origin.x), targetY - origin.y - s * (q.y - origin.y));
    if (goal.s !== before) notify();
  }

  function enter(x = 0.5, y = 0.53, scale = 2.2) {
    measure();
    const qx = base.left + clamp(Number.isFinite(+x) ? +x : 0.5, 0, 1) * base.width;
    const qy = base.top + clamp(Number.isFinite(+y) ? +y : 0.53, 0, 1) * base.height;
    const s = scaleTo(scale, 2.2), c = center();
    active = true;
    scene.classList.add('closeup');
    setView(s, c.x - origin.x - s * (qx - origin.x), c.y - origin.y - s * (qy - origin.y), 420);
    notify();
  }

  function exit() {
    if (!active) return;
    active = false;
    scene.classList.remove('closeup');
    clear();
    goal.s = 1; goal.tx = 0; goal.ty = 0;
    animate(380);
    notify();
  }

  function zoom(factor) {
    if (!active || !Number.isFinite(+factor) || +factor <= 0) return;
    const s = scaleTo(goal.s * +factor), c = center(), q = fromScreen(goal, c.x, c.y), before = goal.s;
    setView(s, c.x - origin.x - s * (q.x - origin.x), c.y - origin.y - s * (q.y - origin.y), 220);
    if (goal.s !== before) notify();
  }

  function startPinch() {
    const [a, b] = pointers.values();
    pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } };
    blockClick = performance.now();
    stop();
    Object.assign(goal, cur);
    for (const id of pointers.keys()) scene.setPointerCapture(id);
  }

  function down(e) {
    blockClick = 0;
    if (!active || modal() || e.target.closest?.('[data-camera-ui]')) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (pointers.has(e.pointerId) || pointers.size >= 2) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 1) drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, moved: false };
    else { drag = null; startPinch(); }
  }

  function move(e) {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    p.x = e.clientX; p.y = e.clientY;
    if (pinch && pointers.size > 1) {
      const [a, b] = pointers.values();
      const d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      zoomAt(cur, pinch.mid.x, pinch.mid.y, cur.s * d / pinch.d, mid.x, mid.y);
      pinch.d = d; pinch.mid = mid;
      e.preventDefault();
      return;
    }
    if (!drag || drag.id !== e.pointerId) return;
    if (!drag.moved) {
      if (Math.hypot(p.x - drag.sx, p.y - drag.sy) < SLOP) return;
      drag.moved = true;
      stop();
      goal.s = cur.s;
      drag.tx = cur.tx; drag.ty = cur.ty;
      scene.setPointerCapture(e.pointerId);
    }
    const next = settle(cur.s, drag.tx + p.x - drag.sx, drag.ty + p.y - drag.sy);
    cur.tx = goal.tx = drag.tx = next.tx;
    cur.ty = goal.ty = drag.ty = next.ty;
    drag.sx = p.x; drag.sy = p.y;
    apply();
    e.preventDefault();
  }

  function up(e) {
    if (!pointers.delete(e.pointerId)) return;
    if (pinch) {
      pinch = null;
      const [id] = pointers.keys();
      if (id !== undefined) {
        const p = pointers.get(id);
        drag = { id, sx: p.x, sy: p.y, moved: false };
      }
    } else if (drag?.id === e.pointerId) {
      if (drag.moved) blockClick = performance.now();
      drag = null;
    }
  }

  function clear() {
    for (const id of pointers.keys()) if (scene.hasPointerCapture(id)) scene.releasePointerCapture(id);
    pointers.clear();
    drag = pinch = null;
  }

  function wheel(e) {
    if (!active || modal() || e.target.closest?.('[data-camera-ui]')) return;
    e.preventDefault();
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? view.height : 1;
    zoomAt(cur, e.clientX, e.clientY, cur.s * Math.exp(-e.deltaY * unit * 0.0015));
  }

  function key(e) {
    if (!active || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || modal()) return;
    if (e.key === 'Escape') { e.preventDefault(); exit(); return; }
    if (e.target instanceof Element && e.target.closest('input, textarea, select, [contenteditable="true"]')) return;
    if (e.key === '+' || e.key === '=') { e.preventDefault(); zoom(1.2); return; }
    if (e.key === '-' || e.key === '_') { e.preventDefault(); zoom(1 / 1.2); return; }
    const pan = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    if (!pan) return;
    e.preventDefault();
    const step = e.shiftKey ? 24 : 64;
    setView(goal.s, goal.tx + pan[0] * step, goal.ty + pan[1] * step, 160);
  }

  function resize() {
    if (!active) return;
    clear();
    const c = center(), q = fromScreen(cur, c.x, c.y);
    enter((q.x - base.left) / base.width, (q.y - base.top) / base.height, cur.s);
  }

  const observer = new ResizeObserver(resize);
  observer.observe(tree);
  observer.observe(scene);
  scene.addEventListener('pointerdown', down);
  scene.addEventListener('wheel', wheel, { passive: false });
  scene.addEventListener('dragstart', e => { if (active) e.preventDefault(); });
  scene.addEventListener('click', e => {
    if (!blockClick || e.detail === 0) return;
    if (performance.now() - blockClick > 700) { blockClick = 0; return; }
    blockClick = 0;
    e.preventDefault();
    e.stopPropagation();
  }, true);
  window.addEventListener('pointermove', move, { passive: false });
  window.addEventListener('pointerup', up);
  window.addEventListener('pointercancel', up);
  window.addEventListener('blur', clear);
  window.addEventListener('keydown', key);

  return {
    enter,
    exit,
    zoom,
    get active() { return active; },
    get scale() { return goal.s; },
  };
}
