#!/usr/bin/env python3
"""把规则套到已经发生过的一波热点上，看哪天报警、哪天判为挤满、那时跟的人结果怎样。

用法：python3 回测.py 题材名开头 平台 [样本.csv]
匹配规则取自 02_题材表.csv。不给样本就用 快照/ 里的全部数据。
过去每个时刻的赞数是按涨赞曲线倒推的：赞(t) = 现在的赞 × (1 - e^(-t/τ)) / (1 - e^(-现在/τ))。
τ 取 12、24、36 小时各算一遍，三列一致才算稳。
"""
import copy
import datetime as dt
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 打分 as S

TAUS = (12, 24, 36)


def replay(vids, now, tau):
    out = []
    for v in vids:
        if v["发布"] > now:
            continue
        w = copy.copy(v)
        full = S.curve((v["obs"][-1][0] - v["发布"]).total_seconds() / 3600, tau)
        like = v["赞"] * S.curve((now - v["发布"]).total_seconds() / 3600, tau) / full
        w["赞"], w["obs"] = like, [(now, like)]
        out.append(w)
    return out


def main():
    name, plat = sys.argv[1:3]
    files = [Path(sys.argv[3])] if len(sys.argv) > 3 else None
    t = next(t for t in S.topics() if t["题材"].startswith(name) and t["平台"] == plat)
    every = S.load(files)
    S.mark_copies(every)
    lvl = S.Level(every, S.all_topics())
    vids = sorted((v for v in every if v["发布"] and S.match(v, t)), key=lambda v: v["发布"])
    end = max(v["obs"][-1][0] for v in vids)
    vids = [v for v in vids if (end - v["发布"]).days < 10]
    start = next(v for v in vids if v["赞"] >= S.P["爆点赞"][plat])
    print(f"# 回测：{t['题材']}（{plat}）\n")
    print(f"样本 {len(vids)} 条，{len({v['作者id'] for v in vids})} 个作者。第一条过线的是 {start['作者']}，{start['发布']:%m-%d %H:%M} 发布，"
          f"现在 {int(start['赞'])} 赞。时间都是北京时间，过去的赞数是倒推的。\n")
    print("| 时刻 | 阶段 / 建议 | 近 7 天作者 | 之后 24 小时发的跟拍 | 其中过 1000 赞 | 中位赞 |\n|---|---|---|---|---|---|")
    now = start["发布"].replace(minute=0) + dt.timedelta(hours=6)
    firsts, last = {x: {} for x in TAUS}, {}
    while now < end + dt.timedelta(hours=6):
        at, got = min(now, end), []
        for x in TAUS:
            r = S.score(replay(vids, at, x), at, lvl, {**S.P, "涨赞曲线小时": {plat: x}})
            firsts[x].setdefault(f"{r['阶段']}/{r['建议']}", at)
            got.append(f"{r['阶段']} / {r['建议']}")
        nxt = [v["赞"] for v in vids if at < v["发布"] <= at + dt.timedelta(hours=24) and v["作者id"] != start["作者id"]
               and (end - v["发布"]).total_seconds() >= 12 * 3600]
        cell = got[1] if len(set(got)) == 1 else "；".join(f"τ={x} {g}" for x, g in zip(TAUS, got))
        ok = sum(n >= 1000 for n in nxt)
        n7 = len({v["作者id"] for v in vids if v["发布"] <= at})
        print(f"| {at:%m-%d %H:%M} | {cell} | {n7} | {len(nxt)} | {ok} | {int(statistics.median(nxt)) if nxt else '-'} |")
        now += dt.timedelta(hours=6)
    print("\n各结论第一次出现的时刻：\n")
    for x in TAUS:
        print(f"- τ={x} 小时：" + "，".join(f"{k} {v:%m-%d %H:%M}" for k, v in firsts[x].items()))


if __name__ == "__main__":
    main()
