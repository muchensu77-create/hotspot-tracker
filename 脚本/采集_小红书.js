// 在小红书搜索页执行。只读页面里已经加载的首屏数据，不发请求。用法同 采集_抖音.js
window.__grab = (keyword, filter) => {
  const st = window.__INITIAL_STATE__;
  const raw = st && st.search && st.search.feeds;
  const feeds = (raw && (raw._value || raw.value || raw)) || [];
  const num = (x) => {
    if (x === undefined || x === null || x === '') return null;
    const m = String(x).match(/([\d.]+)\s*(万|亿)?/);
    return m ? Math.round(parseFloat(m[1]) * (m[2] === '万' ? 1e4 : m[2] === '亿' ? 1e8 : 1)) : null;
  };
  const items = [];
  feeds.forEach((x) => {
    const n = x.noteCard; if (!n) return;
    const i = n.interactInfo || {}, u = n.user || {};
    const pub = ((n.cornerTagInfo || []).find((c) => c.type === 'publish_time') || {}).text || '';
    items.push({ id: x.id, xsec: x.xsecToken || '', desc: n.displayTitle || '', tags: [], pub, type: n.type || '',
      digg: num(i.likedCount), collect: num(i.collectedCount), comment: num(i.commentCount), share: num(i.sharedCount),
      author: u.nickname || u.nickName || '', uid: u.userId || '', fans: null, w: (n.cover || {}).width || 0, h: (n.cover || {}).height || 0, rank: items.length + 1 });
  });
  const blocked = /300031|安全限制|验证码/.test(document.body.innerText.slice(0, 3000));
  if (items.length && !blocked) {
    const f = document.createElement('form');
    f.method = 'POST'; f.enctype = 'text/plain'; f.action = '__ADDR__';
    const t = document.createElement('textarea');
    t.name = 'd';
    t.value = JSON.stringify({ run: '__RUN__', platform: '小红书', keyword, filter, captured: Math.floor(Date.now() / 1000), items });
    f.appendChild(t); f.style.display = 'none';
    document.body.appendChild(f); f.submit(); f.remove();
  }
  return { count: items.length, blocked, top: items.slice(0, 3).map((i) => i.digg + '｜' + i.author + '｜' + i.pub + '｜' + i.desc.slice(0, 20)) };
};
'ok'
