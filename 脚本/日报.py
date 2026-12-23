"""把打分表写成一页日报。由 打分.py 调用，不单独运行。"""
import datetime as dt
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOW = 5


def zan(x):
    return f"{x / 1e4:.1f} 万赞" if x >= 10000 else f"{int(x)} 赞"


def short(t):
    """标题只留第一句，去掉话题和“全片由××制作”。"""
    return (re.split(r"#|【?全片由|「?本作品|【本|\n", t)[0].strip() or t)[:30]


def old(r, now):
    """这个题材这次没搜，结论来自更早的一次，就标出时间。"""
    at = dt.datetime.strptime(r["数据截至"], "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
    return f"（数据截至 {at:%m-%d %H:%M}）" if now - at > dt.timedelta(hours=3) else ""


def block(i, r, rows, now):
    out = [f"## {i}. {r['题材']}（{r['平台']}）：{r['阶段']}，{r['建议']}", "", r["理由"] + "。" + old(r, now)]
    if r.get("跟法") and r["建议"] != "不跟":
        out.append(r["跟法"])
    out.append("")
    if r.get("起点"):
        out.append(f"- 这一波起点：{r['起点']}，[{r['起点作者']}]({r['起点链接']})，这个号同题各条的赞：{r['原创号后续']}")
    if r.get("最快一条"):
        out.append(f"- 近 48 小时涨得最快：[{r['最快作者']}：{short(r['最快标题'])}]({r['最快一条']})，每小时 {zan(r['最快每小时涨赞'])}（{r['涨赞算法']}）")
    out.append(f"- 挤不挤：样本里 {r['作者数']} 个作者 {r['视频数']} 条，近 7 天每天新增 {r['近7天每天新增']}")
    if r.get("跟拍条数"):
        out.append(f"- 跟拍结果：{r['跟拍条数']} 条里 {r['跟拍过千条数']} 条过 1000 赞，中位 {zan(r['跟拍中位赞'])}")
    if r.get("头部时长"):
        out.append(f"- 赞最高的几条时长：{r['头部时长']}")
    if r.get("小号中位赞") != "":
        out.append(f"- 5000 粉以下小号：{r['小号条数']} 条，中位 {zan(r['小号中位赞'])}，最高 {zan(r['小号最高赞'])}")
    for o in rows:
        if o["题材"] == r["题材"] and o["平台"] != r["平台"]:
            top = f"，最高 {zan(o['最高赞'])}" if o.get("最高赞") else ""
            out.append(f"- {o['平台']} 上的同一题材：{o['阶段']}，{o['作者数']} 个作者 {o['视频数']} 条{top}")
    return "\n".join(out) + "\n"


def build(rows, vids, now, run):
    main = [r for r in rows if r["阶段"] not in ("没起量", "样本不足")][:SHOW]
    rest = [r for r in rows if r not in main]
    cur = [v for v in vids if any(b.startswith(run) for b in v["批次"])]
    n = Counter(v["平台"] for v in cur)
    act = Counter(r["建议"] for r in main)
    est = any(r.get("涨赞算法") == "估算" for r in main)
    lines = [f"# 热点日报 {now:%Y-%m-%d %H:%M}（北京时间）", "",
             "，".join(f"{k} {act[k]} 个" for k in ("跟", "改着跟", "盯着", "可做长线", "不跟") if act[k]) + "。", ""]
    for p in dict.fromkeys(r["平台"] for r in rows):
        if not n[p]:
            lines += [f"{p}这次没有采到，下面{p}的判断用的是 {max(r['数据截至'] for r in rows if r['平台'] == p)[5:]} 的数据。", ""]
    lines += [block(i, r, rows, now) for i, r in enumerate(main, 1)]
    if rest:
        lines += ["## 其余在跟踪的题材", "", "| 题材 | 平台 | 阶段 | 建议 | 理由 |", "|---|---|---|---|---|"]
        lines += [f"| {r['题材']} | {r['平台']} | {r['阶段']} | {r['建议']} | {r['理由']}{old(r, now)} |" for r in rest] + [""]
    lines += ["## 口径", "",
              f"本次样本：{'、'.join(f'{k} {c} 条' for k, c in n.items())}。都是平台搜索按相关性或点赞给出的结果，不是全量，条数和作者数只能当下限看。"
              "一周内按播放排的搜索偏向头部，跟拍过千的比例会偏高。"
              + ("标“估算”的涨赞速度是赞数除以发布时长，发布越久越偏低。" if est else "")
              + ("小红书的发布时间最多有半天误差，卡片上没有粉丝数。" if n["小红书"] else ""), ""]
    out = ROOT / "日报" / f"{run}_日报.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
