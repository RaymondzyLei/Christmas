// The public artwork is blank. Only the invited browser stamps the private link.
export async function makePoster(inviteUrl, people) {
  const art = new Image();
  art.src = 'static/img/invitation.webp';
  const [{ encode }] = await Promise.all([import('./vendor/uqr.js'), art.decode()]);
  const canvas = document.createElement('canvas');
  canvas.width = 1024;
  canvas.height = 1536;
  const ctx = canvas.getContext('2d', { alpha: false });
  ctx.drawImage(art, 0, 0, canvas.width, canvas.height);

  // Typeset the blank paper at the foot of the illustration.
  ctx.textAlign = 'center';
  ctx.fillStyle = '#9d2924';
  ctx.font = 'bold 28px Georgia, serif';
  ctx.fillText('✦   CHRISTMAS   ·   2026   ✦', 352, 1219);
  ctx.fillStyle = '#163e3f';
  ctx.font = 'bold 54px "Kaiti SC", KaiTi, "Songti SC", SimSun, serif';
  ctx.fillText('长按识别，来挂愿望', 352, 1304, 465);
  ctx.fillStyle = '#63462e';
  ctx.font = '36px "PingFang SC", "Microsoft YaHei", sans-serif';
  ctx.fillText(people ? `已有 ${people} 位朋友在树下等你` : '来挂第一颗许愿球吧', 352, 1381, 460);

  // Snap every module to whole pixels and retain the four-module quiet zone.
  const { data, size } = encode(inviteUrl, { ecc: 'Q', border: 4 });
  const unit = Math.floor(294 / size);
  const edge = unit * size;
  const left = Math.round(766 - edge / 2);
  const top = Math.round(1297 - edge / 2);
  ctx.fillStyle = '#fffdf6';
  ctx.fillRect(left, top, edge, edge);
  ctx.fillStyle = '#10243c';
  data.forEach((row, y) => row.forEach((dark, x) => {
    if (dark) ctx.fillRect(left + x * unit, top + y * unit, unit, unit);
  }));

  const image = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .94));
  if (!image) throw new Error('Could not encode poster');
  return new File([image], '我们的圣诞树-邀请函.jpg', { type: image.type });
}
