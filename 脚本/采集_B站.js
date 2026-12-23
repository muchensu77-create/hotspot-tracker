// 在 search.bilibili.com 的页面里执行，不用登录。替换 __ADDR__、__RUN__ 后注入一次。
// await window.__grab(['词1','词2'], '一周内·最多播放')   每个词取前 50 条，也可用 '综合'
// await window.__detail(['BV...'])                        补投币、转发、横竖屏、粉丝数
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
window.__grab = async (words, filter) => {
  const out = [];
  for (const w of words) {
    const now = Math.floor(Date.now() / 1000);
    const q = filter === '综合' ? '&order=totalrank' : `&order=click&pubtime_begin_s=${now - 7 * 86400}&pubtime_end_s=${now}`;
    const r = await window.__api(`/x/web-interface/search/type?search_type=video&page=1&page_size=50${q}&keyword=${encodeURIComponent(w)}`);
    if (r.code !== 0) { out.push(`${w}: 接口返回 ${r.code} ${r.message}，已停`); break; }
    const items = (r.data.result || []).filter((x) => x.bvid).map((x, i) => {
      const [s, m = 0, h = 0] = String(x.duration).split(':').map(Number).reverse();
      return { id: x.bvid, desc: x.title.replace(/<[^>]+>/g, ''), tags: String(x.tag || '').split(',').filter(Boolean), ct: x.pubdate,
        dur: s + m * 60 + h * 3600, play: x.play, danmaku: x.video_review, digg: x.like, collect: x.favorites, comment: x.review,
        author: x.author, uid: String(x.mid), rank: i + 1 };
    });
    if (items.length) window.__post(w, filter, items);
    out.push(`${w}: ${items.length} 条，最高 ${Math.max(0, ...items.map((i) => i.play))} 播放`);
    await window.__wait(2000);
  }
  return out;
};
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
