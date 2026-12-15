import { startSnow, setMusic, chime } from './atmosphere.js?v=3';
import { makeTree, styles } from './tree.js?v=4';

const byId = id => document.getElementById(id);
const sheet = byId('sheet');
const panel = byId('panel');
const tree = makeTree({ readWish, showPhoto, toast });
const palette = { red: '冬莓红', gold: '星光金', blue: '雪夜蓝', pink: '糖果粉', green: '松针绿', violet: '星云紫' };
const icon = name => `<svg class="icon" aria-hidden="true"><use href="static/icons.svg#${name}"/></svg>`;
const art = name => `<img class="art" src="static/img/${name}.webp" alt="">`;
const escape = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
const click = (id, action) => { byId(id).onclick = () => action(); };
const lastDay = Date.parse('2026-12-25T00:00:00+08:00');
let state = { invited: false };
let syncTimer, noticeTimer, previewUrl;
let liveView = null;
let submitting = false;
let requestId = 0;
let entering = false;
let pendingAction;

function toast(message) {
  clearTimeout(noticeTimer);
  byId('notice').textContent = message;
  noticeTimer = setTimeout(() => { byId('notice').textContent = ''; }, 3500);
}
function report(message) {
  if (!sheet.open) return toast(message);
  byId('error').textContent = message;
  byId('error').scrollIntoView({ block: 'nearest' });
}
function clearPanel() {
  liveView = null;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  panel.replaceChildren();
  byId('error').textContent = '';
}
function open(title, body, back, size = '') {
  clearPanel();
  sheet.className = size;
  byId('back').hidden = !back;
  byId('back').onclick = back ? () => back() : null;
  byId('heading').textContent = title;
  panel.innerHTML = body;
  if (!sheet.open) sheet.showModal();
  sheet.querySelector('.paper').scrollTop = 0;
  byId('heading').focus({ preventScroll: true });
}
function close() { if (!submitting) sheet.close(); }
click('close', close);
sheet.onclose = clearPanel;
sheet.oncancel = event => { if (submitting) event.preventDefault(); };
sheet.onclick = event => { if (event.target === sheet) close(); };

function countdown(now) {
  const days = Math.ceil((lastDay - now) / 86400000);
  byId('days').innerHTML = days > 0 ? `距圣诞节还有 <b>${days}</b> 天` : '圣诞快乐';
}
function applyState(next) {
  const prev = state;
  state = next;
  countdown(next.now || Date.now());
  tree.display(next);
  const people = next.people?.length || 0;
  const wishes = next.wishes?.length || 0;
  byId('summary').innerHTML = people
    ? `<b>${people}</b> 位朋友相聚树下，挂上了 <b>${wishes}</b> 颗许愿球`
    : '和朋友一起，点亮这个圣诞夜';
  if (prev.invited && !next.invited) sheet.close();
  if (!prev.finale && next.finale && prev.invited) {
    chime('finale');
    toast('树顶的星星亮了，去看看星光名单吧！');
  }
  if (!submitting && sheet.open && next.invited) {
    if (liveView === cabin) {
      if (next.pair.phase !== prev.pair?.phase || next.pair.count !== prev.pair?.count) cabin();
    } else if (liveView === roll) {
      if (next.finale !== prev.finale || people !== prev.people?.length) roll();
    } else liveView?.();
  }
}

async function fetchData(path, body) {
  const options = { headers: { 'X-Tree': '1' }, signal: AbortSignal.timeout(30000) };
  if (body) {
    options.method = 'POST';
    if (body instanceof FormData) options.body = body;
    else {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
  }
  let response, data;
  try {
    response = await fetch(`api/${path}`, options);
    data = await response.json();
  } catch {
    throw new Error('没能连上圣诞树，请检查网络后再试。');
  }
  if (!response.ok) throw new Error(data.error || '操作未完成，请稍后再试。');
  return data;
}
async function request(path, body) {
  const number = ++requestId;
  const data = await fetchData(path, body);
  if (number === requestId) applyState(data);
}
function schedule() {
  clearTimeout(syncTimer);
  if (!state.invited || document.hidden) return;
  const upcoming = [state.drawAt, state.revealAt, state.finaleAt].find(time => time > state.now);
  const delay = upcoming ? Math.min(20000, upcoming - state.now + 100) : 20000;
  syncTimer = setTimeout(refresh, delay);
}
async function refresh() {
  if (submitting) return;
  try { await request('state'); }
  catch (error) { toast(error.message); }
  finally { schedule(); }
}
async function submit(action) {
  if (submitting) return;
  submitting = true;
  clearTimeout(syncTimer);
  byId('error').textContent = '';
  const controls = sheet.querySelectorAll('button, input, textarea');
  const trigger = panel.querySelector('form:focus-within button[type=submit]');
  const label = trigger?.innerHTML;
  if (trigger) trigger.textContent = '正在送达…';
  controls.forEach(el => { el.disabled = true; });
  try { await action(); }
  catch (error) { report(error.message); }
  finally {
    if (trigger) trigger.innerHTML = label;
    controls.forEach(el => { el.disabled = false; });
    submitting = false;
    schedule();
  }
}
function onForm(action) {
  panel.querySelector('form').onsubmit = event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    submit(() => action(data));
  };
}
function inside(action) {
  if (entering) {
    pendingAction = action;
    toast('正在打开邀请函…');
  } else if (state.invited) action();
  else invitation(action);
}
function invitation(next) {
  open('圣诞邀请函', `${art('letter')}
    <p class="center">这棵树只对朋友开放。识别海报二维码、打开邀请链接，或输入朋友发来的邀请码。</p>
    <form id="inviteForm" method="post"><label>邀请码<input name="code" required autocomplete="off" placeholder="粘贴邀请码或邀请链接"></label>
    <button type="submit" class="primary">进入雪夜</button></form>`);
  onForm(async data => {
    const input = data.get('code').trim();
    const code = new URLSearchParams(input.split('#')[1]).get('invite') || input;
    await request('invite', { code });
    if (next) next();
    else sheet.close();
  });
}
function copy(id, text) {
  click(id, async () => {
    try {
      await navigator.clipboard.writeText(text);
      byId(id).innerHTML = `${icon('check')}已复制`;
    } catch {
      if (id === 'copyInvite') panel.querySelector('details').open = true;
      report('请长按上面的内容，手动选择并复制。');
    }
  });
}
async function inviteFriends() {
  const url = `${location.origin}${location.pathname}#invite=${encodeURIComponent(state.invite)}`;
  const count = state.people.length;
  open('分享圣诞邀请函', `
    <div class="poster-preview">
      <p id="drawing" role="status">正在绘制邀请函…</p>
      <img id="invitation" width="1024" height="1536" alt="我们的圣诞树：长按识别二维码，来挂愿望" hidden>
    </div>
    <div class="poster-actions" hidden>
      <button class="primary" id="sendPoster" hidden>${icon('share-network')}分享图片</button>
      <a class="primary" id="savePoster">保存海报</a>
    </div>
    <p class="center" id="posterHint">扫码可查看祝福和照片，请只发给朋友。</p>
    <div class="invite-tools">
      <button class="text" id="copyInvite">${icon('copy')}复制邀请链接</button>
      <details><summary>查看邀请码</summary>
        <label>邀请链接<input type="url" readonly value="${escape(url)}"></label>
        <p>邀请码：<strong>${escape(state.invite)}</strong></p>
      </details>
    </div>`, null, 'invitation');
  copy('copyInvite', url);
  const preview = byId('invitation');
  let file;
  try {
    const { makePoster } = await import('./poster.js');
    file = await makePoster(url, count);
  } catch {
    if (preview.isConnected) {
      preview.parentElement.remove();
      report('海报没有生成，请重新打开邀请函，或先复制邀请链接。');
    }
    return;
  }
  if (!preview.isConnected) return;
  previewUrl = URL.createObjectURL(file);
  preview.src = previewUrl;
  preview.hidden = false;
  byId('drawing').remove();
  const save = byId('savePoster');
  save.download = file.name;
  save.href = previewUrl;
  save.parentElement.hidden = false;
  byId('posterHint').innerHTML = '长按图片也可保存。<br>扫码能看祝福和照片，请只发给朋友。';
  const files = [file];
  if (navigator.share && navigator.canShare?.({ files })) {
    byId('sendPoster').hidden = false;
    save.className = 'secondary';
    click('sendPoster', async () => {
      try {
        await navigator.share({ files });
      } catch (error) {
        if (error.name !== 'AbortError' && preview.isConnected) report('无法打开系统分享，请保存海报后转发。');
      }
    });
  }
}
const nickname = '<label>你的昵称<input name="name" required maxlength="12" autocomplete="nickname" placeholder="让朋友们认出你，最多 12 个字"></label>';
function identity(next, login = false, back = null) {
  open(login ? '找回我的身份' : '你是谁呀？', `
    <form method="post">${nickname}
      ${login ? '<label>个人恢复码<input name="recovery" required autocomplete="off" placeholder="不是群里的邀请码"></label>'
        : '<p>选一个专属昵称。下次打开，还能找到自己的许愿球和秘密配对。</p>'}
      <button class="primary" type="submit">${login ? '找回身份' : '使用这个昵称'}</button>
    </form>
    <button class="text" id="switchMode">${login ? '第一次来，取个昵称' : '换了设备？用恢复码找回身份'}</button>`, back);
  click('switchMode', () => identity(next, !login, back));
  onForm(async data => {
    await request(login ? 'login' : 'register', Object.fromEntries(data));
    await next();
  });
}
function profile() {
  if (!state.me) return identity(profile);
  const { name, recovery } = state.me;
  open('我的身份', `${art('snowman')}<h3 class="center">${escape(name)}</h3>
    <label>个人恢复码<input readonly value="${escape(recovery)}"></label>
    <p>请私下保存。换设备时，打开邀请链接，输入昵称和恢复码，就能找回配对和照片。不要把它发给别人。</p>
    <button class="primary" id="saveKey">${icon('copy')}复制个人恢复码</button>
    <button class="text" id="logout">${icon('sign-out')}退出所有设备</button>`);
  copy('saveKey', recovery);
  click('logout', () => confirmAction('退出所有设备？', '请先保存恢复码和邀请链接，否则将无法找回这个昵称。', '确认退出', profile, async () => {
    await request('logout', {});
    sheet.close();
  }));
}
function confirmAction(title, info, label, back, action) {
  open(title, `<p>${info}</p><div class="row"><button class="secondary" id="cancel">取消</button>
    <button class="primary" id="confirm">${label}</button></div>`, back);
  click('cancel', back);
  click('confirm', () => submit(action));
}

function writeWish(back) {
  const choices = Object.entries(styles).map(([style, label]) => `<label>
    <input type="radio" name="style" value="${style}" ${style === 'glass' ? 'checked' : ''}>
    <span><span class="orb ${style}"></span>${label}</span></label>`).join('');
  const colors = Object.entries(palette).map(([color, label]) => `<label title="${label}">
    <input type="radio" name="color" value="${color}" aria-label="${label}" ${color === 'red' ? 'checked' : ''}>
    <span class="orb ${color}"></span></label>`).join('');
  open('挂一颗许愿球', `<form method="post">
    ${state.me ? `<p>来自 ${escape(state.me.name)}</p>` : nickname}
    <label>写给朋友们的祝福<textarea name="text" required maxlength="120" placeholder="愿我们明年也能一起过圣诞…"></textarea></label>
    <fieldset><legend>挑一件挂饰</legend><div class="choices red" id="choices">${choices}</div></fieldset>
    <fieldset><legend>选一种颜色</legend><div class="palette">${colors}</div></fieldset>
    <button class="primary" type="submit">${icon('sparkle-fill')}挂到树上</button></form>
    ${state.me ? '' : '<button class="text" id="recover">已有昵称？用恢复码登录</button>'}`, back);
  if (!state.me) click('recover', () => identity(() => writeWish(back), true, () => writeWish(back)));
  panel.querySelector('.palette').onchange = event => {
    byId('choices').className = 'choices ' + event.target.value;
  };
  onForm(async data => {
    const { name, color, style, text } = Object.fromEntries(data);
    if (!text.trim()) throw new Error('写一句祝福再挂上去吧。');
    const first = !state.me;
    if (first) await request('register', { name });
    await request('wishes', { text, color, style });
    sheet.close();
    const wish = state.wishes.find(w => w.name === state.me.name);
    tree.arrive(wish.id);
    chime('wish');
    toast(first ? '已挂好！去右上角「我的身份」保存恢复码吧。' : '许愿球挂好啦，点它就能读到祝福。');
  });
}
function wall() {
  const list = state.wishes.map(w => `<button class="wish" data-wish="${w.id}">
    <span class="byline"><span class="sender"><span class="orb ${w.style} ${w.color}"></span>${escape(w.name)}</span>
    <span class="row"><span class="reply-count${w.unread ? ' unread' : ''}">${w.unread ? '新回复' : w.replyCount + ' 条回复'}</span>
      <span class="heart ${w.liked ? 'liked' : ''}">${icon(w.liked ? 'heart-fill' : 'heart')}${w.likes}</span></span></span>
    <span>${escape(w.text)}</span></button>`).join('');
  open('祝福墙', `<button class="primary" id="more">${icon('sparkle-fill')}挂一颗许愿球</button>
    ${list || `${art('letter')}<p class="center">还没有人挂球，第一句祝福就交给你了。</p>`}`, null, 'wide');
  click('more', () => writeWish(wall));
  panel.querySelectorAll('[data-wish]').forEach(el => { el.onclick = () => readWish(+el.dataset.wish, wall); });
  liveView = () => {
    const cards = panel.querySelectorAll('[data-wish]');
    if (cards.length !== state.wishes.length || state.wishes.some((w, i) => w.id !== +cards[i].dataset.wish)) {
      const paper = sheet.querySelector('.paper');
      const top = paper.scrollTop;
      wall();
      paper.scrollTop = top;
      return;
    }
    cards.forEach((card, i) => {
      const counter = card.querySelector('.reply-count');
      const wish = state.wishes[i];
      counter.classList.toggle('unread', wish.unread);
      counter.textContent = wish.unread ? '新回复' : wish.replyCount + ' 条回复';
    });
  };
}
function readWish(id, back = wall, draft = '') {
  const wish = state.wishes.find(w => w.id === id);
  if (!wish) return wall();
  const path = `wishes/${id}/replies`;
  const again = () => readWish(id, back, field?.value);
  const composer = state.me ? `<form class="reply-form" method="post">
    <input name="text" maxlength="120" required aria-label="回复祝福" placeholder="写下你的回复…">
    <button type="submit" class="primary">发送</button></form>`
    : '<button class="secondary" id="startReply">写回复</button>';
  open('一颗许愿球', `<button id="locate" title="在树上看这颗许愿球"><span class="orb focus-orb ${wish.style} ${wish.color}"></span>在树上看</button>
    <blockquote class="message">${escape(wish.text)}</blockquote>
    <p class="center">来自 ${escape(wish.name)}</p>
    <button id="like"></button>
    <section class="thread" aria-labelledby="replyTitle">
      <h3 id="replyTitle">回复 · ${wish.replyCount}</h3>
      ${composer}
      <div id="replies" aria-live="polite"></div>
    </section>`, back);
  click('locate', () => {
    sheet.close();
    tree.locate(id);
  });
  const field = panel.querySelector('input');
  const list = byId('replies');
  const like = byId('like');
  let revision = 0;
  let lastReply, replyCount;
  addRemoveButton('wishes', wish, again, wall);

  function updateLike(current) {
    like.className = current.liked ? 'secondary liked' : 'primary';
    like.ariaPressed = String(current.liked);
    like.innerHTML = `${icon(current.liked ? 'heart-fill' : 'heart')}${current.liked ? '已喜欢' : '喜欢'} · ${current.likes}`;
  }
  click('like', () => {
    if (!state.me) return identity(async () => {
      await request(`wishes/${id}/like`, { liked: true });
      again();
    }, false, again);
    submit(async () => {
      const liked = like.ariaPressed !== 'true';
      await request(`wishes/${id}/like`, { liked });
      updateThread();
      if (liked) {
        chime('like');
        const orb = panel.querySelector('.focus-orb');
        orb?.classList.add('shine');
        orb?.addEventListener('animationend', () => orb.classList.remove('shine'), { once: true });
      }
    });
  });

  async function markRead(through) {
    try {
      const result = await fetchData(`wishes/${id}/read`, { through });
      const current = state.wishes?.find(w => w.id === id);
      if (current?.lastReply === through && current.name === state.me?.name) {
        current.unread = result.unread;
        tree.display(state);
        if (sheet.open && panel.querySelector('[data-wish]')) liveView?.();
      }
    } catch (error) {
      if (list.isConnected) report(error.message);
    }
  }

  function render(replies) {
    const current = state.wishes.find(w => w.id === id);
    if (!current) return wall();
    const changed = current.lastReply !== replies[0]?.id;
    current.replyCount = replyCount = replies.length;
    current.lastReply = lastReply = replies[0]?.id ?? null;
    byId('replyTitle').textContent = `回复 · ${replyCount}`;
    list.innerHTML = replies.map(r => `<article class="reply">
      <div class="byline"><strong>${escape(r.name)}</strong>
        ${r.name === state.me?.name ? `<button class="text danger" data-delete="${r.id}">删除回复</button>` : ''}
      </div><blockquote>${escape(r.text)}</blockquote>
    </article>`).join('') || '<p>还没有回复，来写第一句吧。</p>';
    if (lastReply && current.name === state.me?.name && (current.unread || changed)) {
      markRead(lastReply);
    }
  }
  async function updateThread() {
    const current = state.wishes.find(w => w.id === id);
    if (!current) return wall();
    updateLike(current);
    if (replyCount === current.replyCount && lastReply === current.lastReply) return;
    const load = ++revision;
    if (!current.replyCount) return render([]);
    if (replyCount === undefined) list.textContent = '正在读回复…';
    try {
      const replies = await fetchData(path);
      if (list.isConnected && load === revision) render(replies);
    } catch (error) {
      if (list.isConnected && load === revision) list.textContent = error.message;
    }
  }
  list.onclick = event => {
    const replyId = event.target.closest('[data-delete]')?.dataset.delete;
    if (!replyId) return;
    confirmAction('删除这条回复？', '删除后，朋友们也看不到这条回复了。', '删除', again, async () => {
      const replies = await fetchData(`${path}/${replyId}/delete`, {});
      const current = state.wishes.find(w => w.id === id);
      if (current) {
        current.replyCount = replies.length;
        current.lastReply = replies[0]?.id ?? null;
      }
      again();
    });
  };
  if (field) {
    field.value = draft;
    onForm(async data => {
      const text = data.get('text').trim();
      if (!text) throw new Error('回复不能为空。');
      ++revision;
      render(await fetchData(path, { text }));
      field.value = '';
      chime('wish');
    });
  } else click('startReply', () => identity(again, false, again));
  liveView = updateThread;
  updateThread();
}
function addRemoveButton(type, item, back, after) {
  if (item.name !== state.me?.name) return;
  const noun = type === 'photos' ? '照片' : '祝福';
  panel.insertAdjacentHTML('beforeend', `<button class="text danger" id="remove">${icon('trash')}删除${noun}</button>`);
  const info = type === 'wishes' ? '这颗球下的所有回复也会一起删除，无法撤销。' : '删除后，朋友们也看不到了。此操作无法撤销。';
  click('remove', () => confirmAction(`删除这条${noun}？`, info, '删除', back, async () => {
    await request(`${type}/${item.id}/delete`, {});
    after();
  }));
}

function cabin() {
  const { phase, count, alias, target } = state.pair;
  const joined = state.me?.joined;
  let note, action = '';
  if (phase === 'signup') {
    note = `<h3>${joined ? '你已报名守护精灵' : '偷偷守护一位朋友'}</h3>
      <p>12 月 21 日 20:00 随机配对，先看代号。平安夜 20:00 回到这里，看看你抽中了谁。</p>
      <p>送一句专属祝福就好，不用买礼物。</p>`;
    action = `<button id="join" class="${joined ? 'secondary' : 'primary'}">${joined ? '退出报名' : '我要当守护精灵'}</button>`;
  } else if (phase === 'short') {
    note = '<h3>这次没有成对</h3><p>截止时不足两人报名，去祝福墙给朋友留句话吧。</p>';
  } else if (!joined) {
    note = `<h3>抽签已结束</h3><p>${state.me ? '你没有参加这次抽签，仍然可以送祝福和分享照片。' : '报过名？用报名时的昵称和恢复码查看自己的配对。'}</p>`;
  } else {
    note = `<p>${escape(state.me.name)}，你要守护的是</p><p class="large">${escape(target || alias)}</p>
      <p>${target ? `代号「${escape(alias)}」。现在，给这位朋友送去你的圣诞祝福吧！` : '这只是代号。12 月 24 日 20:00 自动揭晓昵称。'}</p>`;
  }
  open('守护精灵小屋', `${art('cabin')}<div class="stack center">${note}<p>${count} 位朋友报名 · 北京时间</p></div>${action}
    ${!state.me ? '<button class="text" id="known">已报名？找回我的身份</button>' : '<button class="text" id="save">查看我的恢复码</button>'}`);
  liveView = cabin;
  if (action) click('join', () => {
    const join = async () => { await request('pair', { joined: !joined }); cabin(); };
    if (!state.me) identity(join, false, cabin);
    else submit(join);
  });
  if (!state.me) click('known', () => identity(cabin, true, cabin));
  else click('save', profile);
}
function roll() {
  const { finale, threshold, people } = state;
  const names = people.map(name => `<span>${escape(name)}</span>`).join('');
  open('星光名单', `${art('star')}<div class="center stack">
    <h3>${finale ? '我们的圣诞树亮了！' : `已有 ${people.length} 位朋友点亮星光`}</h3>
    ${finale ? '<p>谢谢你们，让今年的冬天有了光。</p>' : `<progress max="${threshold}" value="${people.length}" aria-label="点亮进度"></progress>
    <p>挂祝福、传照片或报名守护精灵都算参与。满 ${threshold} 人或圣诞节零点，整棵树会一起闪耀。</p>`}
    <div class="names">${names || '<p>第一个名字，会是你吗？</p>'}</div></div>
    <button class="primary" id="inviteMore">${icon('share-network')}邀请朋友</button>`);
  liveView = roll;
  click('inviteMore', inviteFriends);
}

function album() {
  const photos = state.photos.map(p => `<button class="memory" data-photo="${p.id}">
    <img src="api/photos/${p.id}?thumb=1" loading="lazy" alt="${escape(p.name)}的照片">
    <span>${escape(p.caption || p.name)}</span></button>`).join('');
  open('树下回忆', `<button id="addPhoto" class="primary">${icon('camera')}留一张照片</button>
    ${photos ? `<div class="album">${photos}</div>` : `${art('album')}<p class="center">合照、晚霞，或放学路上的一场雪。<br>把第一张回忆留在树下吧。</p>`}`, null, 'wide');
  click('addPhoto', () => state.me ? upload() : identity(upload, false, album));
  panel.querySelectorAll('[data-photo]').forEach(el => { el.onclick = () => showPhoto(+el.dataset.photo); });
}
function showPhoto(id) {
  const { photos } = state;
  const pos = photos.findIndex(p => p.id === id);
  if (pos < 0) return album();
  const photo = photos[pos];
  const again = () => showPhoto(id);
  open('树下回忆', `<img class="photo" src="api/photos/${id}" alt="${escape(photo.caption || photo.name + '的照片')}">
    <div class="center"><blockquote>${escape(photo.caption)}</blockquote><p>来自 ${escape(photo.name)}</p></div>
    ${photos.length > 1 ? `<div class="row"><button class="round" id="prev" aria-label="上一张">${icon('caret-left')}</button>
      ${pos+1} / ${photos.length}<button class="round" id="next" aria-label="下一张">${icon('caret-right')}</button></div>` : ''}
    `, album, 'viewer');
  addRemoveButton('photos', photo, again, album);
  if (photos.length > 1) {
    click('prev', () => showPhoto(photos.at(pos - 1).id));
    click('next', () => showPhoto(photos[(pos + 1) % photos.length].id));
  }
  chime('photo');
}
function upload() {
  open('留一张照片', `<form method="post" enctype="multipart/form-data">
    <label>选择照片<input name="file" id="file" type="file" accept="image/*" required></label>
    <img id="preview" class="preview" hidden alt="照片预览">
    <label>配一句话<input name="caption" maxlength="80" placeholder="那天我们一起…（选填）"></label>
    <p>照片只对受邀的朋友可见。上传合照前，请先征得大家同意。</p>
    <button type="submit" class="primary">放到树下</button></form>`, album);
  const preview = byId('preview');
  byId('file').onchange = event => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const file = event.target.files[0];
    preview.hidden = !file;
    if (file) {
      previewUrl = URL.createObjectURL(file);
      preview.src = previewUrl;
    }
  };
  onForm(async data => {
    const file = data.get('file');
    if (file.size > 1500000 || !['image/jpeg', 'image/png', 'image/webp', 'image/gif'].includes(file.type)) {
      try { await preview.decode(); }
      catch { throw new Error('请换一张能在浏览器里打开的照片，比如 JPG 或 PNG。'); }
      const ratio = Math.min(1, 1800 / Math.max(preview.naturalWidth, preview.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(preview.naturalWidth * ratio);
      canvas.height = Math.round(preview.naturalHeight * ratio);
      canvas.getContext('2d').drawImage(preview, 0, 0, canvas.width, canvas.height);
      const image = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .9));
      if (!image) throw new Error('照片太大，换张小一点的试试。');
      data.set('file', image, 'memory.jpg');
    }
    await request('photos', data);
    chime('photo');
    album();
  });
}

function calendar() {
  open('圣诞日历', `<div class="stack">
    <div><h3>现在 · 一起装扮</h3><p>挑一款挂饰写下祝福。点树枝走近，拖动、双指缩放来找朋友的挂饰。金光标记你的祝福，小信封表示有新回复。</p></div>
    <div><h3>12 月 21 日 20:00 · 秘密抽签</h3><p>在精灵小屋自愿报名，至少两人就能抽签。请记下个人恢复码，换设备时用它找回配对。</p></div>
    <div><h3>12 月 24 日 20:00 · 揭晓</h3><p>代号变成朋友的昵称，记得送一句专属祝福。</p></div>
    <div><h3>12 月 25 日 00:00 · 璀璨时刻</h3><p>点树顶的星星看名单。满 ${state.threshold || 20} 人也会提前点亮。以上均为北京时间。</p></div>
    <p>仅限朋友参与。浏览器用 Cookie 记住你的身份。你可以删除自己的祝福、回复和照片。</p>
  </div><button class="primary" id="begin">${state.invited ? '挂一颗许愿球' : '输入邀请码'}</button>`);
  click('begin', () => inside(writeWish));
}
click('calendar', calendar);
const music = byId('music');
const unlock = new AbortController();
let musicAttempt = 0;

async function playMusic(userGesture) {
  if (document.hidden) return;
  const attempt = ++musicAttempt;
  const playing = await setMusic(true);
  if (attempt !== musicAttempt) return;
  if (playing) unlock.abort();
  else if (userGesture && !document.hidden) {
    music.ariaPressed = 'false';
    toast('浏览器未能播放音乐，请检查声音权限。');
  }
}

function firstGesture(event) {
  if (music.contains(event.target)) return;
  unlock.abort();
  playMusic(true);
}
// 受限浏览器的首次 resume() 可能一直处于等待中，不能等它返回后再绑定手势。
for (const type of ['click', 'keydown']) {
  document.addEventListener(type, firstGesture, { capture: true, signal: unlock.signal });
}
document.addEventListener('visibilitychange', () => playMusic(false), { signal: unlock.signal });
click('music', () => {
  unlock.abort();
  const on = music.ariaPressed !== 'true';
  music.ariaPressed = String(on);
  if (on) playMusic(true);
  else {
    musicAttempt++;
    setMusic(false);
  }
});
playMusic(false);
for (const [id, action] of Object.entries({ write: writeWish, wall, cabin, album, roll, topper: roll, share: inviteFriends, profile })) {
  click(id, () => inside(action));
}
click('nearWall', () => inside(wall));
click('nearWrite', () => inside(writeWish));
click('mail', () => inside(() => {
  const wishes = state.wishes;
  if (wishes.length) readWish(wishes[Math.floor(Math.random() * wishes.length)].id);
  else wall();
}));
const greetings = ['嘘，点一下左边的信箱，能随机读到一封祝福。', '我的围巾有点长，分你一半吧！', '今天也要记得，给好久没见的朋友发条消息。', '我替你看着这棵树，明天也要来哦。'];
let greeting = 0;
click('snowman', () => { toast(greetings[greeting++ % greetings.length]); chime('like'); });

async function enter() {
  const code = new URLSearchParams(location.hash.slice(1)).get('invite');
  entering = true;
  try {
    if (code) {
      await request('invite', { code });
      history.replaceState(null, '', location.pathname);
      if (byId('inviteForm')) sheet.close();
    } else await request('state');
    if (pendingAction) {
      toast('');
      if (state.invited) pendingAction();
      else invitation(pendingAction);
    }
  } catch (error) {
    if (code || pendingAction) invitation(pendingAction);
    report(error.message);
  } finally {
    entering = false;
    pendingAction = null;
    schedule();
  }
}
countdown(Date.now());
startSnow(byId('snow'));
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(syncTimer);
  else if (state.invited) refresh();
});
window.addEventListener('hashchange', () => { if (location.hash.startsWith('#invite=')) enter(); });
enter();
