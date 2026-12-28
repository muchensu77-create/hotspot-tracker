"""把打分表写成一页日报。由 打分.py 调用，不单独运行。"""
import datetime as dt
import re
from collections import Counter
from pathlib import Path

import 图和话

ROOT = Path(__file__).resolve().parent.parent
SHOW = 6
ACT = ("跟", "改着跟", "盯着", "可做长线")


def zan(x):
    x = float(x)
    return f"{x / 1e4:.1f} 万赞" if x >= 10000 else f"{int(x)} 赞"


def short(t):
    """标题只留第一句，去掉话题和“全片由××制作”。"""
    return (re.split(r"#|【?全片由|「?本作品|【本|\n", t)[0].strip() or t)[:30]


def old(r, now):
    """这个题材这次没搜，结论来自更早的一次，就标出时间。"""
    at = dt.datetime.strptime(r["数据截至"], "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
    return f"（数据截至 {at:%m-%d %H:%M}）" if now - at > dt.timedelta(hours=3) else ""


def tier(r, k):
    """一档小号的跟拍成绩：条数、过万条数、中位、最高。"""
    if not int(r[f"{k}条数"]):
        return "没搜到"
    mid = f"中位 {zan(r[f'{k}中位赞'])}" if r[f"{k}中位赞"] != "" else "条数太少不算中位"
    return f" {r[f'{k}条数']} 条，{r[f'{k}过万条数']} 条过万，{mid}，最高 {zan(r[f'{k}最高赞'])}"


def block(i, name, rs, now):
    """一个题材一节，两个平台各一行。"""
    live = [r for r in rs if r["建议"] in ACT]
    out = [f"## {i}. {name}：" + "，".join(f"{r['平台']} {r['建议']}" for r in rs), ""]
    if live[0].get("跟法"):
        out += [live[0]["跟法"], ""]
    for r in rs:
        out.append(f"- **{r['平台']}**（{r['阶段']}）：{r['理由']}。{old(r, now)}")
        if r["建议"] not in ACT:
            continue
        if r.get("起点"):
            copies = f"，另有 {r['搬运条数']} 条搬运或同一条片子没算" if r.get("搬运条数") else ""
            out.append(f"  - 起点 {r['起点']} [{r['起点作者']}]({r['起点链接']})，这个号同题各条的赞：{r['原创号后续']}。搜到 {r['作者数']} 个作者 {r['视频数']} 条{copies}")
        if r.get("最快一条"):
            out.append(f"  - 近 48 小时涨得最快：[{r['最快作者']}：{short(r['最快标题'])}]({r['最快一条']})，每小时 {zan(r['最快每小时涨赞'])}（{r['涨赞算法']}）")
        if r["平台"] != "B站" and r.get("1000粉内条数") not in ("", None):  # B站 只有少数作者查了粉丝数
            out.append(f"  - 小号跟拍：1000 粉以下{tier(r, '1000粉内')}；5000 粉以下{tier(r, '小号')}")
        if r.get("头部时长"):
            out.append(f"  - 赞最高的几条时长：{r['头部时长']}")
    return "\n".join(out) + "\n"


def changes(rows, before):
    prev = {(r["题材"], r["平台"]): r for r in before}
    out = []
    for r in rows:
        b = prev.get((r["题材"], r["平台"]))
        if not b:
            out.append(f"- 新加：{r['题材']}（{r['平台']}），{r['阶段']}，{r['建议']}")
        elif b["建议"] != r["建议"]:
            out.append(f"- {r['题材']}（{r['平台']}）：从{b['建议']}变成{r['建议']}")
    return out


def build(rows, before, vids, now, run):
    cur = [v for v in vids if any(b.startswith(run) for b in v["批次"])]
    n = Counter(v["平台"] for v in cur)
    names = list(dict.fromkeys(r["题材"] for r in rows if r["建议"] in ACT))
    main = names[:SHOW]
    rest = [r for r in rows if r["题材"] not in main]
    lines = [f"# 热点日报 {now:%Y-%m-%d %H:%M}（北京时间）", ""]
    for p in dict.fromkeys(r["平台"] for r in rows):
        if not n[p]:
            lines += [f"{p}这次没有采到，下面{p}的判断用的是 {max(r['数据截至'] for r in rows if r['平台'] == p)[5:]} 的数据。", ""]
    diff = changes(rows, before)
    lines += 图和话.section(now, run)
    lines += ["## 和上一份比", ""] + (diff or ["建议都没变。"]) + [""]
    lines += [block(i, x, [r for r in rows if r["题材"] == x], now) for i, x in enumerate(main, 1)]
    if rest:
        lines += ["## 其余在跟踪的题材", "", "| 题材 | 平台 | 阶段 | 建议 | 理由 |", "|---|---|---|---|---|"]
        lines += [f"| {r['题材']} | {r['平台']} | {r['阶段']} | {r['建议']} | {r['理由']}{old(r, now)} |" for r in rest] + [""]
    lines += ["## 口径", "",
              f"本次样本：{'、'.join(f'{k} {c} 条' for k, c in n.items())}。都来自平台搜索，条数和作者数只能当下限看。"
              "抖音的分数是和粉丝量差不多的号比，50 分是平时水平；样本来自综合搜索，偏向出成绩的片子。"
              "小号跟拍只算起点之后别人发的，搬运和原创号自己的不算，5000 粉以下包含 1000 粉以下。"
              "B站 按发布时间取全部投稿，和同期普通 AI 视频比。"
              "图和话那一栏按标题匹配，阶段用抖音 1 万赞的爆款线算；片子是不是 AI 做的按平台的 AI 声明和标签数。"
              "标“估算”的涨赞速度按涨赞曲线算，标“实测”的是两次采集相减。", ""]
    out = ROOT / "日报" / f"{run}_日报.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
