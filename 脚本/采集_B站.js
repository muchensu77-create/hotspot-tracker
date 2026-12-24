// 在 search.bilibili.com 的页面里执行，不用登录。替换 __ADDR__、__RUN__ 后注入一次。
// await window.__grab(['词1','词2'], '一周内·最多播放')   每个词取前 50 条，也可用 '综合'
// await window.__trend(['题材的深挖词'])                   按发布时间取近六天的全部投稿，看普通号跟拍的真实成绩
// await window.__base()                                   取两三天前发布的普通 AI 视频当基线，每次运行跑一次
// await window.__count(['短语1','短语2'])                 数标题里带这个短语的作者，附赞最高的 4 个标题，用来看是不是同一回事
// await window.__detail(['BV...'])                        补投币、转发、横竖屏、粉丝数
// 每个动作都要一两分钟，超过 30 秒的别 await，存到 window.__res 里过会儿再取
window.__post = (keyword, filter, items) => {
  const f = document.createElement('form');
  f.method = 'POST'; f.enctype = 'text/plain'; f.action = '__ADDR__';
  const t = document.createElement('textarea');
  t.name = 'd';
  t.value = JSON.stringify({ run: '__RUN__', platform: 'B站', keyword, filter, captured: Math.floor(Date.now() / 1000), items });
  f.appendChild(t); f.style.display = 'none';
  document.body.appendChild(f); f.submit(); f.remove();
};
window.__api = async (path) => (await fetch('https://api.bilibili.com' + path, { credentials: 'include' })).json();
window.__wait = (ms) => new Promise((r) => setTimeout(r, ms));
window.__search = async (w, q, page = 1) => {
  const r = await window.__api(`/x/web-interface/search/type?search_type=video&page=${page}&page_size=50${q}&keyword=${encodeURIComponent(w)}`);
  await window.__wait(1500);
  if (r.code !== 0) throw new Error(`${w}: 接口返回 ${r.code} ${r.message}，已停`);
  const items = (r.data.result || []).filter((x) => x.bvid).map((x, i) => {
    const [s, m = 0, h = 0] = String(x.duration).split(':').map(Number).reverse();
    return { id: x.bvid, desc: x.title.replace(/<[^>]+>/g, ''), tags: String(x.tag || '').split(',').filter(Boolean), ct: x.pubdate,
      dur: s + m * 60 + h * 3600, play: x.play, danmaku: x.video_review, digg: x.like, collect: x.favorites, comment: x.review,
      author: x.author, uid: String(x.mid), rank: (page - 1) * 50 + i + 1 };
  });
  return { items, total: r.data.numResults || 0 };
};
// 从 a 小时前到 b 小时前发布的，新的在前
window.__span = (a, b) => { const n = Math.floor(Date.now() / 1000); return `&order=pubdate&pubtime_begin_s=${n - a * 3600}&pubtime_end_s=${n - b * 3600}`; };
window.__each = async (words, fn) => {
  const out = [];
  try { for (const w of words) out.push(await fn(w)); } catch (e) { out.push(String(e.message)); }
  return out;
};
window.__grab = (words, filter) => window.__each(words, async (w) => {
  const n = Math.floor(Date.now() / 1000);
  const { items } = await window.__search(w, filter === '综合' ? '&order=totalrank' : `&order=click&pubtime_begin_s=${n - 7 * 86400}&pubtime_end_s=${n}`);
  if (items.length) window.__post(w, filter, items);
  return `${w}: ${items.length} 条，最高 ${Math.max(0, ...items.map((i) => i.play))} 播放`;
});
window.__trend = (words) => window.__each(words, async (w) => {
  const got = [];
  for (const [name, a, b] of [['近三天·最新', 72, 0], ['前三天·最新', 144, 72], ['两天前·最新', 72, 48]]) {
    if (name === '两天前·最新' && got[0] < 100) break; // 量不大的题材，前两段已经取全
    let all = [];
    for (let p = 1; p <= 2; p++) {
      const { items, total } = await window.__search(w, window.__span(a, b), p);
      all = all.concat(items);
      if (total <= p * 50 || items.length < 40) break;
    }
    if (all.length) window.__post(w, name, all);
    got.push(all.length);
  }
  return `${w}: 近三天 ${got[0]} 条，前三天 ${got[1]} 条${got[2] === undefined ? '' : `，两天前 ${got[2]} 条`}`;
});
window.__base = () => window.__each(['AI动画', 'AI短片', 'AIGC', 'AI搞笑'], async (w) => {
  const { items } = await window.__search(w, window.__span(72, 48));
  if (items.length) window.__post(w, '两天前·基线', items);
  return `${w}: 基线 ${items.length} 条`;
});
window.__count = (words) => window.__each(words, async (w) => {
  const parts = w.split(' '), n = [];
  let all = [];
  for (const [a, b] of [[144, 72], [72, 0]]) {
    const { items } = await window.__search(w, window.__span(a, b));
    const hit = items.filter((i) => parts.every((k) => i.desc.includes(k)));
    n.push(new Set(hit.map((i) => i.uid)).size);
    all = all.concat(hit);
  }
  const top = all.sort((x, y) => y.digg - x.digg).slice(0, 4).map((i) => `${i.desc.slice(0, 26)}(${i.digg}赞)`).join(' / ');
  return `${w}: 前三天 ${n[0]} 人，近三天 ${n[1]} 人。${top}`;
});
window.__detail = async (ids) => {
  const items = [], fans = {};
  for (const id of ids) {
    const v = await window.__api('/x/web-interface/view?bvid=' + id);
    if (v.code !== 0) { items.push(null); if (v.code === -412 || v.code === -352) break; continue; }
    const d = v.data, s = d.stat, mid = String(d.owner.mid);
    if (!(mid in fans)) { const c = await window.__api('/x/web-interface/card?mid=' + mid); fans[mid] = c.code === 0 ? c.data.card.fans : null; await window.__wait(500); }
    items.push({ id, desc: d.title, tags: [], ct: d.pubdate, dur: d.duration, w: d.dimension.width, h: d.dimension.height, play: s.view, danmaku: s.danmaku,
      digg: s.like, coin: s.coin, collect: s.favorite, comment: s.reply, share: s.share, author: d.owner.name, uid: mid, fans: fans[mid] });
    await window.__wait(500);
  }
  const ok = items.filter(Boolean);
  if (ok.length) window.__post('详情', '详情' + Date.now(), ok);
  return `${ok.length}/${ids.length} 条`;
};
'ok'
