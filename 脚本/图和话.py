#!/usr/bin/env python3
"""热榜里和 AI、教育、职场有关的图、话和事：挑词，算抖音上的成绩，给日报出一栏。

用法：
  python3 图和话.py 头条 批次号     取头条热榜，和抖音、微博的榜存在一起
  python3 图和话.py 挑 [批次号]     列出这一批榜上的词，沾边的排在前面
  python3 图和话.py 看              按 07_图和话.csv 算一遍，打印日报里那一栏，再列出每条匹配到的标题
"""
import csv
import datetime as dt
import json
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 打分 as S

ROOT = S.ROOT
BOARDS = ROOT / "文案"
TABLE = ROOT / "07_图和话.csv"
HEAD = ["抓取时间", "榜", "名次", "词条", "热度", "上榜时间"]
TOUTIAO = "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc"
KIND = {
    "AI": re.compile(r"AI(?![a-z])|人工智能|大模型|词元|token|豆包|千问|元宝|kimi|deepseek|GPT|claude|gemini|anthropic|openai|智能体|具身|机器人|算法", re.I),
    "教育": re.compile(r"高考|中考|考研|考试|模考|零模|[一二三]模|一诊|作文|试卷|数学|语文|学校|大学|高校|学院|高中|初中|小学|学生|同学|老师|教师|教授|班主任|专业|毕业|论文|保研|上学|放学|开学|寒假|期末|校园|录取|学历|文凭|硕士|博士|研究生|家长|教育|课堂|作业|补课"),
    "职场": re.compile(r"裁员|加班|年终|打工|上班|下班|职场|职业|老板|工资|薪|辞职|离职|就业|失业|招聘|面试|求职|考公|公务员|社保|退休|35岁|实习|程序员|岗位|工位|同事|牛马|KPI|调休|外卖员", re.I),
}
MADE = re.compile(r"#\S*ai(?:短片|动画|视频|创作|漫|短剧|生成|绘画|剧)|aigc|即梦|可灵|seedance|libtv|小云雀", re.I)
zan = lambda x: f"{x / 1e4:.1f} 万" if x >= 10000 else f"{int(x)} "


def boards(run=""):
    out = []
    for f in sorted(BOARDS.glob(f"{run}*_热榜.csv")):
        out += [{**r, "批次": f.name.removesuffix("_热榜.csv")} for r in csv.DictReader(f.open(encoding="utf-8-sig"))]
    return out


def table():
    return list(csv.DictReader(TABLE.open(encoding="utf-8-sig"))) if TABLE.exists() else []


def hit(text, t):
    text = re.sub(r"\s", "", text)
    return re.search(t["匹配"], text, re.I) and not (t["排除"] and re.search(t["排除"], text, re.I))


def toutiao(run):
    req = urllib.request.Request(TOUTIAO, headers={"User-Agent": "Mozilla/5.0"})
    data = json.load(urllib.request.urlopen(req, timeout=20))["data"]
    path, now = BOARDS / f"{run}_热榜.csv", dt.datetime.now(S.CN)
    new = not path.exists()
    BOARDS.mkdir(exist_ok=True)
    with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f)
        w.writerows([HEAD] if new else [])
        w.writerows([f"{now:%Y-%m-%d %H:%M}", "头条", i, x["Title"], x.get("HotValue", ""), ""] for i, x in enumerate(data, 1))
    print(f"头条 {len(data)} 条 -> {path.name}")


def pick(run):
    every, known = boards(), table()
    run = run or max(r["批次"] for r in every)
    past = defaultdict(set)
    for r in every:
        past[r["词条"]].add(r["批次"])
    cur = {}
    for r in every:
        if r["批次"] == run:
            cur.setdefault(r["词条"], []).append(f"{r['榜']}{r['名次']}")
    # 作品挂着的热点，不在前 50 名的也能看到
    for f in BOARDS.glob(f"{run}_简介.csv"):
        n = Counter(re.sub(r"^.{2,4}[：:]", "", r["关联热点"]) for r in csv.DictReader(f.open(encoding="utf-8-sig")) if r["关联热点"])
        for w, c in n.items():
            cur.setdefault(w, []).append(f"{c}条作品挂着")
    near, rest = [], []
    for w, where in cur.items():
        kinds = [k for k, p in KIND.items() if p.search(w)]
        old = next((t for t in known if hit(w, t)), None)
        seen = len(past[w] - {run})
        note = (f"，已收（{old['状态']}）" if old else "") + (f"，之前 {seen} 批也在" if seen else "")
        if kinds:
            near.append(f"{'/'.join(kinds)}｜{w}（{'、'.join(where)}{note}）")
        elif not all(x.startswith("头条") for x in where):  # 头条剩下的都是时政和体育新闻，不列
            rest.append(w)
    print(f"{run} 沾边的 {len(near)} 个：", *near, "", f"抖音和微博其余 {len(rest)} 个，扫一眼有没有漏：", "、".join(rest), sep="\n")


def measure(vs, now):
    """vs 是抖音上讲同一张图、同一句话的作品，照着发的也算。只看最近这一波，断档 7 天以上的旧作品不算。"""
    vs = sorted((v for v in vs if v["发布"] and v["发布"] <= now), key=lambda v: v["发布"])
    for i in range(len(vs) - 1, 0, -1):
        if (vs[i]["发布"] - vs[i - 1]["发布"]).days >= 7:
            vs = vs[i:]
            break
    if not vs:
        return None
    tau, line = S.P["涨赞曲线小时"]["抖音"], S.P["爆点赞"]["抖音"]
    guess = lambda v: v["赞"] / S.curve(S.age(v, now), tau) if S.age(v, now) >= 3 else v["赞"]
    recent = [v for v in vs if S.age(v, now) <= S.P["窗口小时"]]
    first = next((v for v in vs if v["赞"] >= line), None)
    if not first:
        stage = "还没起量"
    elif S.age(first, now) <= S.P["窗口小时"]:
        stage = "刚起"
    elif max(map(guess, recent), default=0) <= max(map(guess, vs)) * S.P["在退比例"]:
        stage = "在退"
    else:
        stage = "正热"
    return {"阶段": stage, "条": vs, "近": recent,
            "小号": [v for v in vs if v["粉丝"] is not None and v["粉丝"] < 1000],
            "AI": [v for v in vs if v.get("AI声明") == "1" or MADE.search(v["标题"] + " " + v["话题"])]}


def best(vs, key="赞"):
    v = max(vs, key=lambda v: v[key] or 0)
    return f"[{zan(v[key] or 0)}{'赞' if key == '赞' else '次转发'}]({v['链接']})（{v['作者']}，{v['发布']:%m-%d %H:%M}）"


def collect(vids=None):
    """跟踪中的每条图和话配上抖音成绩：[(表里那行, 抖音最近一次搜的时间, 成绩)]，没搜到的成绩是 None。日报和看板共用。"""
    vids = [v for v in vids or S.load(hot=True) if v["平台"] == "抖音"]
    when = {}
    for v in vids:
        for w in v["词"]:
            when[w] = max(when.get(w, v["obs"][-1][0]), v["obs"][-1][0])
    items = []
    for t in table():
        if t["状态"] == "跟踪":
            at = when.get(t["搜索词"])
            items.append((t, at, measure([v for v in vids if hit(v["标题"] + v["话题"], t)], at) if at else None))
    order = {"刚起": 0, "正热": 1, "还没起量": 2, "在退": 3}
    items.sort(key=lambda x: (order[x[2]["阶段"]] if x[2] else 4, -max((v["赞"] for v in x[2]["条"]), default=0) if x[2] else 0))
    return items


def section(now, run):
    """日报里的一栏。"""
    n = Counter("抖音" if r["榜"] in ("热榜", "上升") else r["榜"] for r in boards(run))
    out = ["## 热榜里的图和话", ""]
    look = "看了" + "、".join(f"{k} {n[k]} 条" for k in ("抖音", "微博", "头条") if n[k]) if n else "这次没取到热榜"
    if n and not n["抖音"]:
        look += "，抖音热榜没取到"
    live = [t for t in table() if t["状态"] == "跟踪"]
    if not live:
        return out + [f"今天没有。{look}。" if n else f"{look}。", ""]
    items = collect()
    today = f"{now:%Y-%m-%d}"
    fresh = sum(t["收录日期"] == today for t in live)
    out += [f"{f'今天新收 {fresh} 条' if fresh else '今天没有新的'}，{look}。", ""]
    for i, (t, at, m) in enumerate(items, 1):
        out += [f"### {i}. {t['内容']}（{t['形式']}，{t['类']}，{m['阶段'] if m else '抖音没搜到'}）", "", f"- 出处：{t['出处']}" + (f"，起点 {t['起点']}" if t["起点"] else "")]
        if m:
            vs, two = m["条"], m["近"]
            out.append(f"- 抖音：搜到 {len({v['作者id'] for v in vs})} 个作者 {len(vs)} 条，最早 {vs[0]['发布']:%m-%d %H:%M}。最高 {best(vs)}，转发最多的 {best(vs, '转')}。"
                       + (f"近 48 小时新发 {len(two)} 条，最好的 {zan(max(v['赞'] for v in two))}赞" if two else "近 48 小时没搜到新发的"))
            out.append("- 1000 粉以下的号：" + (f"{len(m['小号'])} 条，最高 {best(m['小号'])}" if m["小号"] else "没搜到"))
            out.append("- 带 AI 声明或 AI 标签的：" + (f"{len(m['AI'])} 条，最高 {best(m['AI'])}" if m["AI"] else "没搜到"))
        if t["备注"]:
            out.append(f"- {t['备注']}")
        if at and abs(now - at) > dt.timedelta(hours=1):
            out.append(f"- 数据截至 {at:%m-%d %H:%M}")
        out.append("")
    return out


def main():
    cmd, arg = (sys.argv[1:] + ["", ""])[:2]
    if cmd == "头条" and arg:
        toutiao(arg)
    elif cmd == "挑":
        pick(arg)
    elif cmd == "看":
        vids = S.load(hot=True)
        now = max(v["obs"][-1][0] for v in vids)
        print("\n".join(section(now, max((r["批次"] for r in boards()), default=""))))
        for t in table():
            if t["状态"] == "跟踪":
                print(f"== {t['内容']}")
                for v in sorted((v for v in vids if v["平台"] == "抖音" and v["发布"] and hit(v["标题"] + v["话题"], t)), key=lambda v: -v["赞"])[:40]:
                    print(f"{v['发布']:%Y-%m-%d %H:%M}", int(v["赞"]), int(v["转"] or 0), int(v["粉丝"] or 0), "AI" if v.get("AI声明") == "1" else "", v["作者"], v["标题"][:60], sep="｜")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
