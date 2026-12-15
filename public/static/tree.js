import { createCamera } from './camera.js?v=4';

export const styles = {
  glass: '玻璃球', snow: '雪花球', stripe: '糖果球', stars: '星月球', ginger: '姜饼人', bell: '金铃铛',
};

// The first six cover the glass ornaments already painted on the tree.
const branches = [
  [57.5,25.8], [35,37.8], [70.5,54.4], [25,51.9], [76,66.4], [24.2,73.8],
  [47,57], [48,43], [42,22], [58,72], [36,67], [52,80],
];
const reserved = [[38,29],[65,42],[32,63]]; // painted bows
let spacing = 13;
let candidate = 0;
let pass = 0;

// An append-only, deterministic sequence in portrait coordinates. Slot n never
// depends on the number of visitors, viewport size, or which wishes still exist.
function branch(slot) {
  while (branches.length <= slot) {
    if (candidate >= 480) {
      spacing *= .82;
      pass++;
      candidate = 0;
    }
    const k = ++candidate + pass * 480;
    // Leave a clear band above the photos, mailbox and snowman even on short phones.
    const y = 19 + 59 * ((k * .61803398875) % 1);
    const spread = Math.min(y * 1.07 - 4, y > 73 ? 65 : 76);
    const x = 50 + ((k * .75487766625) % 1 - .5) * spread;
    const tooClose = ([u,v], gap) => (x-u)**2 + ((y-v)*1.25)**2 < gap*gap;
    if (reserved.some(p => tooClose(p, 7)) || branches.some(p => tooClose(p, spacing))) continue;
    branches.push([x,y,spacing]);
  }
  return branches[slot];
}
const garland = [
  [55.8,15.7],[50.8,19.7],[43.3,23.1],[63.5,28.5],[53.8,33],[45.3,30.4],
  [30,41],[39.9,43.4],[44,45.2],[55.2,44.1],[58.7,42.9],[68,50.4],
  [60,53.6],[21.3,55.5],[29.3,57.2],[40,60.5],[51.4,63.3],[60,63.8],
  [69.5,61.7],[77.5,57.6],[19,65.7],[29.6,71.2],[39.6,72.9],[49,75.1],
  [54,77.4],[64.7,76.8],[76.5,74],[83.7,69],
];

export function makeTree({ readWish, showPhoto, toast }) {
  const scene = document.querySelector('.scene');
  const tree = document.getElementById('tree');
  const lights = document.getElementById('lights');
  const balls = document.getElementById('balls');
  const prints = document.getElementById('prints');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const positions = new Map();
  const bulbs = garland.map(([x,y], index) => {
    const light = document.createElement('span');
    light.className = 'bulb';
    light.style.cssText = `left:${x}%;top:${y}%;--delay:${-((index * 137) % 300) / 100}s`;
    lights.append(light);
    return light;
  });
  const explore = document.getElementById('explore');
  const leave = document.getElementById('leaveTree');
  const mine = document.getElementById('locateMine');
  const zoomLevel = document.getElementById('zoomLevel');
  const zoomIn = document.getElementById('zoomIn');
  const zoomOut = document.getElementById('zoomOut');
  const overviewUI = scene.querySelectorAll('.toolbar,.dock,.prop,#explore,#approach,.skip');
  const cameraUI = scene.querySelectorAll('[data-camera-ui]');
  const fir = tree.querySelector('.fir');
  let nearImage;
  let mineIds = [];
  let selected;
  let active = false;
  let maxId = null;

  const camera = createCamera({ scene, tree, onChange(near, scale) {
    zoomLevel.textContent = scale.toFixed(1) + '×';
    zoomIn.disabled = scale >= 5.5;
    zoomOut.disabled = scale <= 1.35;
    if (near === active) return;
    active = near;
    for (const item of overviewUI) item.inert = near;
    for (const item of cameraUI) item.hidden = !near;
    if (near && !nearImage) {
      nearImage = new Image();
      nearImage.onload = () => { fir.src = nearImage.src; };
      nearImage.src = 'static/img/fir-near.webp';
    }
    if (!near) selected = null;
    (near ? leave : explore).focus({ preventScroll: true });
  }});
  function approach() {
    camera.enter();
    toast('拖动看树枝，双指或滚轮缩放');
  }
  explore.onclick = approach;
  document.getElementById('approach').onclick = approach;
  leave.onclick = () => camera.exit();
  zoomIn.onclick = () => camera.zoom(1.28);
  zoomOut.onclick = () => camera.zoom(1 / 1.28);
  mine.onclick = () => locate(mineIds[(mineIds.indexOf(selected) + 1) % mineIds.length]);

  function locate(id) {
    const hook = positions.get(id);
    if (!hook) return;
    selected = id;
    const [x,y] = branch(+hook.dataset.slot);
    camera.enter(x/100, y/100, Math.max(2.5, camera.scale));
    hook.focus({ preventScroll: true });
    flash(hook, 'beacon');
  }

  function place(wish) {
    const [x,y] = branch(wish.slot);
    const hook = document.createElement('button');
    hook.className = 'bauble';
    hook.dataset.id = wish.id;
    hook.dataset.slot = wish.slot;
    hook.style.left = x + '%';
    hook.style.top = y + '%';
    hook.style.setProperty('--weight', wish.slot < 6 ? 1 : [.9, .99, .84][wish.slot % 3]);
    const charm = document.createElement('span');
    charm.className = 'orb ' + wish.color + ' ' + wish.style;
    hook.append(charm);
    hook.onclick = () => readWish(wish.id);
    balls.append(hook);
    positions.set(wish.id, hook);
    return hook;
  }

  function decorate(wishes, me, invited) {
    const ids = new Set(wishes.map(w => w.id));
    for (const [id, hook] of positions) {
      if (ids.has(id)) continue;
      positions.delete(id);
      hook.remove();
    }
    mineIds = [];
    let lastSlot = 0;
    for (const wish of wishes) {
      const hook = positions.get(wish.id) || place(wish);
      lastSlot = Math.max(lastSlot, wish.slot);
      const own = wish.name === me?.name;
      if (own) mineIds.push(wish.id);
      hook.classList.toggle('mine', own);
      hook.classList.toggle('unread', wish.unread);
      hook.ariaLabel = `${wish.name}的${styles[wish.style]}${wish.unread ? '，有新回复' : ''}`;
      if (maxId !== null && wish.id > maxId) flash(hook, 'shine');
      else if (Number(hook.dataset.likes) < wish.likes) flash(hook, 'shine');
      hook.dataset.likes = wish.likes;
    }
    maxId = invited ? wishes[0]?.id || 0 : null;
    mine.hidden = mineIds.length === 0;
    mine.textContent = mineIds.length > 1 ? '找我的 · ' + mineIds.length : '找我的挂饰';
    document.getElementById('wall').classList.toggle('unread', wishes.some(w => w.unread));
    // Shrink the ornaments rather than dropping older wishes. Keep the painted
    // tree and all its hit regions in one coordinate system when zooming.
    const size = Math.min(10.8, branches[lastSlot][2] || 10.8);
    tree.style.setProperty('--hook', size + '%');
  }

  function flash(hook, animation) {
    if (!hook || reduced.matches) return;
    hook.classList.add(animation);
    hook.addEventListener('animationend', () => hook.classList.remove(animation), { once: true });
  }

  function display(state) {
    const { wishes = [], photos = [], people = [], finale = false } = state;
    decorate(wishes, state.me, state.invited);
    tree.classList.toggle('finale', finale);
    const stage = [6, 11, 21, 36].filter(n => people.length >= n).length;
    scene.dataset.stage = stage;
    scene.style.setProperty('--growth', stage);
    bulbs.forEach((b,i) => { b.hidden = !finale && i % 5 > stage; });
    const recent = photos.slice(0, 3);
    if (recent.map(p => p.id).join() !== prints.dataset.items) {
      prints.dataset.items = recent.map(p => p.id).join();
      prints.replaceChildren(...recent.map(photo => {
        const button = document.createElement('button');
        button.className = 'print';
        const img = new Image();
        img.alt = `查看${photo.name}的照片`;
        img.src = `api/photos/${photo.id}?thumb=1`;
        button.append(img);
        button.onclick = () => showPhoto(photo.id);
        return button;
      }));
    }
  }
  return { display, locate, arrive(id) {
    const hook = positions.get(id);
    hook?.classList.remove('shine');
    if (active) locate(id);
    else flash(hook, 'arrive');
  }};
}
