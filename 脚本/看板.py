#!/usr/bin/env python3
"""把最新一次的结果写成手机看的网页 docs/index.html，GitHub Pages 直接显示它。

用法：
  python3 看板.py      用本地最新的快照和打分表生成。同步.py 发布 会自动跑一次
"""
import csv
import datetime as dt
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 打分 as S
import 图和话 as H
from 日报 import short, tier, zan as likes

ROOT = S.ROOT
OUT = ROOT / "docs" / "index.html"
REPO = "https://github.com/muchensu77-create/hotspot-tracker"
DAYS = 14
GROUPS = ("跟", "改着跟", "可做长线", "盯着")
HOT = {"刚起": "new", "正热": "hot"}
esc = lambda x: html.escape(str(x), quote=True)


def zan(x):
    x = float(x)
    return f"{x / 1e4:.1f} 万" if x >= 10000 else f"{int(x)}"


def link(url, text):
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{text}</a>' if str(url).startswith("https://") else text


def chart(vs, at):
    """每个发布日最高的一条。最近两天着色，和“近 48 小时”对得上：按离抓取时刻满 24 小时分格，不按日历日。"""
    day = [None] * DAYS
    for v in vs:
        i = DAYS - 1 - int(S.age(v, at) // 24)
        if 0 <= i < DAYS and (not day[i] or v["赞"] > day[i]["赞"]):
            day[i] = v
    top = max((v["赞"] for v in day if v), default=0)
    if not top:
        return ""
    bars, said = "", []
    for i, v in enumerate(day):
        if not v:
            bars += "<i></i>"
            continue
        note = f"{v['发布']:%m-%d}　{likes(v['赞'])}"
        said.append(f"{v['发布']:%m-%d} {likes(v['赞'])}")
        cls = ' class="now"' if i >= DAYS - 2 else ""
        bars += f'<i{cls} style="--h:{max(v["赞"] / top * 100, 2):.0f}%" data-t="{esc(note)}"></i>'
    peak = max((v for v in day if v), key=lambda v: v["赞"])
    first = at - dt.timedelta(days=DAYS)
    return (f'<div class="chart"><p><span>每天最高赞</span><output>{peak["发布"]:%m-%d}　{likes(peak["赞"])}</output></p>'
            f'<div class="bars" role="img" aria-label="每天最高赞：{esc("，".join(said))}">{bars}</div>'
            f'<p class="axis"><span>{first:%m-%d}</span><span>{at:%m-%d}</span></p></div>')


def works(pairs):
    """点开后的作品链接：[(名目, 作品)]，同一条作品只留第一次。"""
    out, seen = "", set()
    for name, v in pairs:
        if v and v["id"] not in seen:
            seen.add(v["id"])
            out += "<li>" + link(v["链接"], f'<b>{name}</b><span>{esc(short(v["标题"]))}</span><em>{esc(v["作者"])}　{v["发布"]:%m-%d}　{likes(v["赞"])}</em>') + "</li>"
    return f'<ul class="works">{out}</ul>' if out else ""


def card(title, chips, stats, graph, more):
    chips = "".join(f'<span class="chip {c}">{esc(t)}</span>' for t, c in chips if t)
    stats = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in stats)
    return (f'<article><h3>{esc(title)}</h3><p class="chips">{chips}</p>' + (f"<dl>{stats}</dl>" if stats else "") + graph
            + (f"<details><summary>详情</summary>{more}</details>" if more else "") + "</article>")


def top(vs):
    return max(vs, key=lambda v: v["赞"], default=None)


def like(v):
    return zan(v["赞"]) if v else "无"


def stale(at, now):
    return f"数据 {at:%m-%d}" if now - at > dt.timedelta(hours=12) else ""


def pictures(vids, now):
    out = ""
    for t, at, m in H.collect(vids):
        chips = [(m["阶段"] if m else "抖音没搜到", HOT.get(m["阶段"], "") if m else ""), (t["类"], ""), (t["形式"], ""), (stale(at, now) if at else "", "")]
        facts = [("出处", t["出处"]), ("起点", t["起点"]), ("备注", t["备注"])]
        stats, graph, more = [], "", "".join(f"<p><b>{k}</b>{esc(x)}</p>" for k, x in facts if x)
        if m:
            vs, small = m["条"], m["小号"]
            stats = [("最高赞", like(top(vs))), ("近 48 小时最高", like(top(m["近"]))), ("1000 粉以下最高", like(top(small)))]
            graph = chart(vs, at)
            more += works([("最高赞", top(vs)), ("近 48 小时", top(m["近"])), ("1000 粉以下", top(small)), ("AI 做的", top(m["AI"])),
                           ("转发最多", max(vs, key=lambda v: v["转"] or 0))])
        out += card(t["内容"], chips, stats, graph, more)
    return f'<div class="cards">{out}</div>' if out else '<p class="none">这次没有</p>'


def topic(r, t, vids, was, now):
    at = S.ptime(r["数据截至"])
    vs = [v for v in vids if S.match(v, t) and v["发布"] and v["发布"] <= at and not v.get("搬运")
          and (at - v["发布"]).days <= S.P["常青最多回看天"]]
    recent = [v for v in vs if S.age(v, at) <= S.P["窗口小时"]]
    move = "新收" if was is None else f"上次{was}" if was != r["建议"] else ""
    chips = [(r["阶段"], HOT.get(r["阶段"], "")), (move, "move"), (stale(at, now), "")]
    stats = [("最高赞", like(top(vs))), ("近 48 小时最高", like(top(recent)))]
    small = None
    if r["平台"] == "抖音":  # 和日报一样只算跟拍的
        best = r.get("1000粉内最高赞") or ""
        small = next((v for v in vs if best and v["粉丝"] is not None and v["粉丝"] < 1000 and v["赞"] == float(best)), None)
        stats.append(("1000 粉以下最高", zan(best) if best else "无"))
    else:
        n = re.search(r"(\d+) 条跟拍里 (\d+) 条过 (\d+) 赞", r["跟拍说明"])
        stats.append((f"跟拍过 {n[3]} 赞", f"{n[2]}/{n[1]}") if n else ("跟拍", "太少"))
    more = f"<p><b>跟法</b>{esc(r['跟法'])}</p>" if r["跟法"] else ""
    more += f"<p><b>依据</b>{esc(r['理由'])}</p>"
    if r["平台"] == "抖音" and r.get("1000粉内条数") not in ("", None):
        more += f"<p><b>小号跟拍</b>1000 粉以下{esc(tier(r, '1000粉内'))}；5000 粉以下{esc(tier(r, '小号'))}</p>"
    if r.get("头部时长"):
        more += f"<p><b>高赞时长</b>{esc(r['头部时长'])}</p>"
    by = {v["链接"]: v for v in vs}
    more += works([("最高赞", top(vs)), ("近 48 小时", top(recent)), ("涨得最快", by.get(r.get("最快一条"))), ("起点", by.get(r.get("起点链接"))),
                   ("1000 粉以下", small)])
    return card(r["题材"], chips, stats, chart(vs, at), more)


def topics(plat, rows, before, vids, now):
    rows = [r for r in rows if r["平台"] == plat]
    table = {(t["题材"], t["平台"]): t for t in S.all_topics()}
    prev = {(r["题材"], r["平台"]): r["建议"] for r in before}
    out = ""
    for g in GROUPS:
        cards = [topic(r, table[r["题材"], plat], vids, prev.get((r["题材"], plat)), now) for r in rows if r["建议"] == g]
        if cards:
            out += f'<section><h2>{g}<small>{len(cards)}</small></h2><div class="cards">{"".join(cards)}</div></section>'
    rest = [r for r in rows if r["建议"] not in GROUPS]
    if rest:
        out += (f'<details class="rest"><summary>不跟<small>{len(rest)}</small></summary><ul>'
                + "".join(f"<li><b>{esc(r['题材'])}</b><span>{esc(r['阶段'])}</span><p>{esc(r['理由'])}</p></li>" for r in rest) + "</ul></details>")
    return out or '<p class="none">这次没有</p>'


def build():
    every = S.load(hot=True)
    vids = S.load()
    S.mark_copies(vids)
    sheets = sorted((ROOT / "打分表").glob("*_打分.csv"))
    rows, before = [list(csv.DictReader(f.open(encoding="utf-8-sig"))) for f in (sheets[-1], sheets[-2])] if len(sheets) > 1 else (
        list(csv.DictReader(sheets[-1].open(encoding="utf-8-sig"))), [])
    run, now = sheets[-1].name.removesuffix("_打分.csv"), max(v["obs"][-1][0] for v in every)
    fill = {"__TIME__": f"{now:%m-%d %H:%M}", "__EPOCH__": str(int(now.timestamp())), "__REPO__": REPO,
            "__DAILY__": f"{REPO}/blob/main/日报/{run}_日报.md",
            "__PICS__": pictures(every, now), "__DY__": topics("抖音", rows, before, vids, now), "__BILI__": topics("B站", rows, before, vids, now)}
    page = (ROOT / "脚本" / "看板模板.html").read_text("utf-8")
    for k, x in fill.items():
        page = page.replace(k, x)
    OUT.parent.mkdir(exist_ok=True)
    (OUT.parent / ".nojekyll").touch()
    OUT.write_text(page, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    f = build()
    print(f"-> {f.relative_to(ROOT)}，{f.stat().st_size / 1e3:.0f} KB")
