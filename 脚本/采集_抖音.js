// 在抖音搜索页执行。只读页面里已经加载出来的卡片，不发请求。
// 执行前替换 __ADDR__（接收服务打印的地址）、__RUN__（本次批次号）。
// 注入一次后，在站内搜索框换词、滚三屏，再调用 window.__grab('关键词', '综合')。整页刷新后要重新注入。
// 页面里一直藏着一个看不见的验证码 iframe，所以只认显示出来的。
window.__cap = () => [...document.querySelectorAll('#captcha_container, iframe[src*="verify"]')].some((e) => {
  const r = e.getBoundingClientRect(), c = getComputedStyle(e);
  return r.width > 50 && r.height > 50 && c.display !== 'none' && c.visibility !== 'hidden';
}) || /请选择所有符合|拖拽到下方|请完成下列验证/.test(document.body.innerText);
window.__items = () => {
  const pick = (el) => {
    const k = Object.keys(el).find((k) => k.startsWith('__reactFiber'));
    let f = k && el[k];
    for (let i = 0; i < 8 && f; i++, f = f.return) {
      const p = f.memoizedProps;
      if (p && p.itemInfo && (p.itemInfo.awemeInfo || p.itemInfo.awemeId)) return p.itemInfo.awemeInfo || p.itemInfo;
    }
    return null;
  };
  const seen = new Set(), items = [];
  document.querySelectorAll('li').forEach((el) => {
    const a = pick(el);
    if (!a || !a.awemeId || seen.has(a.awemeId)) return;
    seen.add(a.awemeId);
    const v = a.video || {}, s = a.stats || {}, u = a.authorInfo || {};
    items.push({
      id: String(a.awemeId), desc: a.desc || '',
      tags: (a.textExtra || []).map((t) => t.hashtagName).filter(Boolean),
      ct: a.createTime, dur: Math.round((v.duration || 0) / 1000), w: v.width || 0, h: v.height || 0,
      digg: s.diggCount, collect: s.collectCount, comment: s.commentCount, share: s.shareCount,
      author: u.nickname || '', uid: u.secUid || '', fans: u.followerCount,
      ai: ((a.riskInfos || {}).content || '').includes('AI') ? 1 : 0, rank: items.length + 1,
      hot: (a.hotList && a.hotList.hotTitle) || '',
    });
  });
  return items;
};
window.__post = (platform, keyword, filter, items) => {
    const f = document.createElement('form');
    f.method = 'POST'; f.enctype = 'text/plain'; f.action = '__ADDR__';
    const t = document.createElement('textarea');
    t.name = 'd';
    t.value = JSON.stringify({ run: '__RUN__', platform, keyword, filter, captured: Math.floor(Date.now() / 1000), items });
    f.appendChild(t); f.style.display = 'none';
    document.body.appendChild(f); f.submit(); f.remove();
};
window.__grab = (keyword, filter) => {
  const items = window.__items(), captcha = window.__cap();
  if (items.length && !captcha) window.__post('抖音', keyword, filter, items);
  return { count: items.length, captcha, url: decodeURIComponent(location.pathname),
    days: items.filter((i) => Date.now() / 1000 - i.ct < 7 * 86400).length,
    top: items.slice(0, 6).map((i) => i.digg + '｜' + i.author + '｜' + new Date(i.ct * 1000 + 288e5).toISOString().slice(5, 10) + '｜' + i.desc.slice(0, 24)) };
};
// 抖音热榜，页面自己用的接口，登录后直接读。await window.__hot()
window.__hot = async () => {
  const r = await fetch('/aweme/v1/web/hot/search/list/?device_platform=webapp&aid=6383&channel=channel_pc_web&detail_list=1', { credentials: 'include' });
  const d = (await r.json()).data || {}, items = [];
  for (const [list, name] of [[d.word_list, '热榜'], [d.trending_list, '上升']])
    (list || []).forEach((w, i) => items.push({ id: String(w.sentence_id || ''), list: name, rank: w.position || i + 1, word: w.word, heat: w.hot_value || '', ct: w.event_time }));
  if (items.length) window.__post('抖音热榜', '热榜', '热榜', items);
  return items.length + ' 条';
};
'ok'
