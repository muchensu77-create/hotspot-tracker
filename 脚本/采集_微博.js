// 在 https://s.weibo.com/top/summary?cate=realtimehot 执行，不用登录。只读榜上的词，不点进话题。
// 执行前替换 __ADDR__（接收服务打印的地址）、__RUN__（本次批次号）。
(() => {
  const items = [];
  document.querySelectorAll('td.td-02').forEach((td) => {
    const a = td.querySelector('a'), href = a && a.getAttribute('href');
    if (!a || !href || href.startsWith('javascript')) return; // 没有真链接的是广告位
    const heat = ((td.querySelector('span') || {}).textContent || '').match(/\d+/);
    items.push({ list: '微博', rank: items.length + 1, word: a.textContent.trim(), heat: heat ? heat[0] : '' });
  });
  if (!items.length) return '没读到热搜，看看是不是跳到登录页了';
  const f = document.createElement('form');
  f.method = 'POST'; f.enctype = 'text/plain'; f.action = '__ADDR__';
  const t = document.createElement('textarea');
  t.name = 'd';
  t.value = JSON.stringify({ run: '__RUN__', platform: '微博热榜', keyword: '微博热搜', filter: '热榜', captured: Math.floor(Date.now() / 1000), items });
  f.appendChild(t); f.style.display = 'none';
  document.body.appendChild(f); f.submit(); f.remove();
  return items.length + ' 条，第一条：' + items[0].word;
})();
