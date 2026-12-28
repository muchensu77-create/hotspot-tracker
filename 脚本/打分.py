#!/usr/bin/env python3
"""读快照，找候选词，给题材打分。

用法：
  python3 打分.py 雷达 [批次号]   列出这一批里没归进任何题材的爆款，写进 05_雷达台账.csv 等着判断
  python3 打分.py 候选 [批次号]   从最近一批快照里找多个作者同时在用的词，写到 打分表/
  python3 打分.py 打分            按 02_题材表.csv 给每个题材打分，写到 打分表/，并生成日报草稿
"""
import bisect
import csv
import datetime as dt
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CN = dt.timezone(dt.timedelta(hours=8))
P = json.loads((ROOT / "03_规则参数.json").read_text("utf-8"))
STOP = set("视频 作品 本作品 制作 生成 内容 本内容 使用 创作 模型 作者 我们 你们 一个 什么 就是 可以 这个 这样 自己 "
           "抖音 抖音精选 小红书 合集 原创 动画 短片 短剧 漫剧 剧情 教程 提示词 创作者 计划 创作者计划 成长计划 "
           "版本 完整版 上集 下集 第一集 第二集 大家 真的 没有 不是 还是 如何 怎么 已经 今天 时候 出来 起来".split())
STOP_RE = re.compile(r"^(ai|aigc|ai视频|ai动画|ai短片|ai短剧|ai漫剧|ai创作.*|.*创作者.*计划|.*成长计划|抖音.*|.*模型.*|\d+)$", re.I)


def ptime(s):
    return dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=CN)


def num(x):
    return float(x) if x not in ("", None) else None


def load(files=None, hot=False):
    """按平台+视频 id 合并多次快照。obs 是 [(抓取时间, 赞)]。搜“图和话”得到的多半不是 AI 视频，hot=True 才带上。"""
    vids = {}
    for f in sorted(files or (ROOT / "快照").glob("*.csv")):
        for r in csv.DictReader(f.open(encoding="utf-8-sig")):
            if num(r["赞"]) is None or r["筛选"] == "图话" and not hot:
                continue
            k = (r["平台"], r["视频id"])
            v = vids.setdefault(k, {"平台": r["平台"], "id": r["视频id"], "obs": [], "词": set(), "批次": set(), "筛选": set()})
            v["obs"].append((ptime(r["抓取时间"]), num(r["赞"])))
            v["词"].add(r["关键词"])
            v["批次"].add(f.stem)
            v["筛选"].add(r["筛选"])
            new = dict(标题=r["标题"], 话题=r["话题"], 作者=r["作者"], 作者id=r["作者id"] or r["作者"], 粉丝=num(r["粉丝数"]),
                       发布=ptime(r["发布时间"]) if r["发布时间"] else None, 时长=r["时长秒"], 屏=r["横竖屏"], 链接=r["链接"],
                       播放=num(r.get("播放")), 转=num(r.get("转")), 藏=num(r.get("藏")), 投币=num(r.get("投币")), AI声明=r.get("AI声明"))
            v.update({a: b for a, b in new.items() if b not in (None, "") or a not in v})  # 后抓的空值不覆盖先抓的
    for v in vids.values():
        v["obs"].sort()
        v["赞"] = v["obs"][-1][1]
    return list(vids.values())


def searched():
    """每个词最近一次是什么时候搜的，键是 (平台, 词)；(平台, "") 是这个平台最近一次采集。"""
    last = {}
    for f in (ROOT / "快照").glob("*.csv"):
        for r in csv.DictReader(f.open(encoding="utf-8-sig")):
            if r["筛选"] == "图话":
                continue
            t = ptime(r["抓取时间"])
            for k in ((r["平台"], r["关键词"]), (r["平台"], "")):
                last[k] = max(last.get(k, t), t)
    return last


def curve(hours, tau):
    return 1 - math.exp(-max(hours, 0.5) / tau)


def age(v, now=None):
    return ((now or v["obs"][-1][0]) - v["发布"]).total_seconds() / 3600


def final(v):
    """按涨赞曲线推到涨完时的赞数，新片旧片才能放在一起比。"""
    return max(v["赞"], 1) / curve(max(age(v), 6), P["涨赞曲线小时"][v["平台"]])


def hourly(v, tau):
    """两次快照隔 3 小时以上就相减，否则按涨赞曲线在当前时刻的斜率估。"""
    t1, l1 = v["obs"][-1]
    for t0, l0 in reversed(v["obs"][:-1]):
        h = (t1 - t0).total_seconds() / 3600
        if h >= 3:
            return (l1 - l0) / h, "实测"
    x = max(age(v), 1) / tau
    return l1 * math.exp(-x) / (tau * (1 - math.exp(-x))), "估算"


def core(title):
    """标题正文，去掉话题和“全片由××制作”。"""
    return re.split(r"#|全片由|「?本作品|本片由|【?本内容", title)[0]


def mark_copies(vids):
    """不同作者、标题几乎一样、时长差不到 2 秒，后发的那条记为搬运。两个平台一起比。"""
    by = defaultdict(list)
    for v in vids:
        t = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", core(v["标题"]) or v["标题"])[:40]
        g = {t[i:i + 2] for i in range(len(t) - 1)}
        if v["发布"] and len(g) >= 4 and str(v["时长"]).isdigit() and int(v["时长"]) > 5:
            by[int(v["时长"])].append((v, g))
    for d in list(by):
        for v, g in by[d]:
            for w, h in by[d] + by.get(d + 1, []):
                if v["作者"] != w["作者"] and len(g & h) >= 0.6 * max(len(g), len(h)):
                    max(v, w, key=lambda x: x["发布"])["搬运"] = True


def ols(X, Y):
    n = len(X[0])
    m = [[sum(x[i] * x[j] for x in X) for j in range(n)] + [sum(x[i] * y for x, y in zip(X, Y))] for i in range(n)]
    for i in range(n):
        k = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[k] = m[k], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [a - f * b for a, b in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


class Level:
    """跟拍水平。

    抖音：先按粉丝数和新旧算出这条平时该有多少赞，再看实际成绩在所有深挖样本里排第几（0 到 1，0.5 是平时水平）。
    B站：普通 AI 视频两三天后中位只有几个赞，看按时间取的跟拍里有几成进了同期前一成。
    """

    def __init__(self, vids, rows):
        deep = {t["深挖搜索词"] for t in rows if t["平台"] == "抖音" and t["深挖搜索词"]}
        last = max(v["obs"][-1][0] for v in vids)
        pool = [v for v in vids if v["平台"] == "抖音" and v["词"] & deep and self.usable(v) and (last - v["发布"]).days <= 30]
        self.k = self.r = None
        if len(pool) >= 100:
            self.k = ols([self.feat(v) for v in pool], [math.log10(final(v)) for v in pool])
            self.r = sorted(self.rest(v) for v in pool)
        base = sorted(v["赞"] for v in vids if v["平台"] == "B站" and any("基线" in x for x in v["筛选"]))
        self.line = max(base[int(len(base) * 0.9)], 20) if len(base) >= 80 else None

    @staticmethod
    def usable(v):
        return v["发布"] and v["粉丝"] is not None and age(v) >= 12 and not v.get("搬运")

    @staticmethod
    def feat(v):
        return 1, math.log10(v["粉丝"] + 100), 1 if age(v) <= 72 else 0

    def rest(self, v):
        return math.log10(final(v)) - sum(a * b for a, b in zip(self.k, self.feat(v)))

    def rank(self, v):
        return bisect.bisect_left(self.r, self.rest(v)) / len(self.r)

    def of(self, plat, follow, now):
        """返回 (水平, 说明)。样本不够时水平是 None。"""
        if plat == "抖音" and self.r:
            use = [v for v in follow if self.usable(v)]
            new = [v for v in use if age(v, now) <= 72]
            use, word = (new, "近三天") if len(new) >= 3 else (use, "")
            if len(use) >= 3:
                m = (sum(map(self.rank, use)) + 2) / (len(use) + 4)  # 往 0.5 收一点，免得三五条就下结论
                return m, f"{word}{' ' if word else ''}{len(use)} 条跟拍平均 {m * 100:.0f} 分（同粉丝量的号平时是 50 分）"
        if plat == "B站" and self.line:
            use = [v for v in follow if any("最新" in x for x in v["筛选"]) and 24 <= age(v) <= 168]
            if len(use) >= 5:
                n = sum(v["赞"] >= self.line for v in use)
                return (n + 1) / (len(use) + 10), f"近一周 {len(use)} 条跟拍里 {n} 条过 {int(self.line)} 赞（普通 AI 视频 10 条里 1 条）"
        return None, "跟拍还太少，看不出普通号跟不跟得动"


def score(vids, now, lvl, p=P):
    """给一个题材（同一平台的一组视频）打分。now 之后发布的视频不参与。"""
    every = sorted((v for v in vids if v["发布"] and v["发布"] <= now and (now - v["发布"]).days <= p["常青最多回看天"]), key=lambda v: v["发布"])
    vs = [v for v in every if not v.get("搬运")]
    out = {"视频数": len(vs), "作者数": len({v["作者id"] for v in vs}), "搬运条数": len(every) - len(vs)}
    if not vs or len(vs) < 3 and not any(v["赞"] >= p["爆点赞"][v["平台"]] / 5 for v in vs):
        return {**out, "阶段": "样本不足", "建议": "继续看", "理由": f"只搜到 {len(vs)} 条，都没起量"}
    plat, win = vs[0]["平台"], p["窗口小时"]
    tau = p["涨赞曲线小时"][plat]
    for v in vs:
        v["每小时"], v["算法"] = hourly(v, tau)
        v["预计赞"] = v["赞"] / curve(age(v, now), tau) if age(v, now) >= 3 else v["赞"]
    hot_like, hot_rate = p["爆点赞"][plat], p["爆点每小时赞"][plat]
    hits = [v for v in vs if v["赞"] >= hot_like]
    recent = [v for v in vs if age(v, now) <= win]
    perday = defaultdict(int)
    for v in vs:
        perday[v["发布"].date()] += 1
    weeks = {v["发布"].isocalendar()[:2] for v in hits}
    span = (vs[-1]["发布"] - vs[0]["发布"]).days
    wide = [v for v in vs if "综合" in v.get("筛选", ())] or vs  # 按时间搜的只有新片，不能拿来算新片占比
    in7 = sum(age(v, now) <= 168 for v in wide) / len(wide)
    out.update({
        "近7天每天新增": " ".join(str(perday[now.date() - dt.timedelta(days=i)]) for i in range(6, -1, -1)),
        "近48小时新作者": len({v["作者id"] for v in recent}), "最高赞": int(max(v["赞"] for v in vs)),
    })
    # 一波热点的起点：最近一段没有断档（7 天）的爆点里最早那条
    start = None
    for v in reversed(hits):
        if start is None or (start["发布"] - v["发布"]).days < 7:
            start = v
        else:
            break
    if start:
        slack = dt.timedelta(hours=24 if plat == "小红书" else 0)  # 小红书发布时间有半天误差
        own = [v for v in vs if v["作者id"] == start["作者id"] and v["发布"] >= start["发布"] - slack]
        own.sort(key=lambda v: (v is not start, v["发布"]))
        out.update({"起点": start["发布"].strftime("%m-%d %H:%M"), "起点作者": start["作者"], "起点链接": start["链接"],
                    "原创号后续": "、".join(f"{v['赞'] / 1e4:.1f}万" if v["赞"] >= 10000 else str(int(v["赞"])) for v in own)})
    # 跟拍：不是原创号发的、起点之后的、不是搬运的
    follow = [v for v in vs if not start or v["发布"] > start["发布"] and v["作者id"] != start["作者id"]]
    # 小号的跟拍成绩分两档列。发出不到 12 小时的计条数，不进中位数
    for name, cap in (("小号", p["小号粉丝上限"]), ("1000粉内", 1000)) if any(v["粉丝"] is not None for v in follow) else ():
        few = [v for v in follow if v["粉丝"] is not None and v["粉丝"] < cap]
        ripe = [v["赞"] for v in few if age(v, now) >= 12]
        out.update({f"{name}条数": len(few), f"{name}中位赞": int(statistics.median(ripe)) if len(ripe) >= p["小号样本下限"] else "",
                    f"{name}最高赞": int(max(v["赞"] for v in few)) if few else "", f"{name}过万条数": sum(v["赞"] >= 10000 for v in few)})
    m, words = lvl.of(plat, follow, now)
    lo, hi = p["跟拍水平"].get(plat, (0, 1))
    grade = "看不出" if m is None else "差" if m < lo else "好" if m >= hi else "平"
    out.update({"跟拍水平": round(m, 2) if m is not None else "", "跟拍评级": grade, "跟拍说明": words})
    top = max(recent, key=lambda v: v["每小时"], default=None)
    if top:
        out.update({"最快每小时涨赞": int(top["每小时"]), "涨赞算法": top["算法"], "最快一条": top["链接"],
                    "最快作者": top["作者"], "最快标题": top["标题"][:40]})
    best = sorted(vs, key=lambda v: -v["赞"])[:5]
    secs = [int(v["时长"]) for v in best if str(v["时长"]).isdigit()]
    out["头部时长"] = "、".join(f"{x // 60}:{x % 60:02d}" for x in secs)
    peak = max(v["预计赞"] for v in vs)
    rec_best = max((v["预计赞"] for v in recent), default=0)

    def done(stage, advice, why):
        return {**out, "阶段": stage, "建议": advice, "理由": why}

    rising = [v for v in recent if v["每小时"] >= hot_rate and v["赞"] >= hot_like / 5]
    if not hits and not rising:
        return done("没起量", "不跟", f"没有一条到 {hot_like} 赞")
    if not hits:
        return done("刚起", "盯着", f"{rising[0]['作者']} 每小时涨 {int(rising[0]['每小时'])} 赞，还没到爆款线")
    if span >= p["常青跨度天"] and len(weeks) >= p["常青周数"] and in7 <= p["常青近7天占比上限"]:
        week_best = max((v["赞"] for v in vs if age(v, now) <= 168), default=0)
        why = f"半年内 {len(weeks)} 个不同的周出过爆款，近 7 天最好的一条 {int(week_best)} 赞；{words}"
        return done("常青", {"好": "可做长线", "差": "不跟"}.get(grade, "盯着"), why)
    since = age(start, now)
    # B站 没人看的投稿太多，只数有水花的作者
    seen = [v for v in vs if age(v, now) <= 168 and (plat != "B站" or not lvl.line or v["赞"] >= lvl.line)]
    crowd = len({v["作者id"] for v in seen} | {start["作者id"]})
    others = [v for v in recent if v["作者id"] != start["作者id"]]
    if len({v["作者id"] for v in vs}) == 1:
        return done("单号在做", "盯着", f"近 7 天只有 {start['作者']} 一个号在发，还没人跟")
    if since > win and not others:
        if since > 168 or crowd >= p["挤满作者数"]:
            return done("在退", "不跟", f"近 {win} 小时没搜到别人的新片")
        return done("正热", "盯着", f"起点距今 {since / 24:.1f} 天，{crowd} 个作者，近 {win} 小时没搜到别人的新片")
    if since > win and grade != "好" and rec_best <= peak * p["在退比例"]:
        return done("在退", "不跟", f"近 {win} 小时最好的一条不到峰值的两成；{words}")
    stage = "刚起" if since <= win else "已挤满" if crowd >= p["挤满作者数"] else "正热"
    why = f"起点距今 {since / 24:.1f} 天，近 7 天 {crowd} 个作者；{words}"
    if grade == "差":
        return done(stage, "不跟", why)
    if grade == "好":
        return done(stage, "跟" if crowd < p["挤满作者数"] else "改着跟", why)
    if grade == "平":
        return done(stage, "改着跟" if crowd < p["太挤作者数"] else "不跟", why)
    return done(stage, "改着跟" if since <= 2 * win else "盯着", why)


def grams(title):
    t = re.sub(r"[#@]\S+|https?://\S+", " ", title)
    t = re.sub(r"[【\[][^】\]]*(制作|平台|内容|作品|模型|计划|活动|位赛|片场|制作人|放映厅|小剧场|巡礼|大赛|公开赛)[^】\]]*[】\]]", " ", t)
    seen = set()
    for seg in re.findall(r"[\u4e00-\u9fff]+|[A-Za-z][A-Za-z0-9.]+", t):
        if re.match(r"[A-Za-z]", seg):
            seen.add(seg.lower())
            continue
        for n in range(2, 9):
            seen.update(seg[i:i + n] for i in range(len(seg) - n + 1))
    edge = "的了是在和与我你他她它这那个就都也不被把让给对从到会能要有一二三第什么吗呢吧啊"
    return {w for w in seen if w[0] not in edge and w[-1] not in edge}


def candidates(vids, run):
    now = max(v["obs"][-1][0] for v in vids if any(b.startswith(run) for b in v["批次"]))
    cur = [v for v in vids if any(b.startswith(run) for b in v["批次"]) and v["发布"] and (now - v["发布"]).days < 7]
    seeds = {re.sub(r"\s", "", w).lower() for v in cur for w in v["词"]}
    use, tagged = defaultdict(list), defaultdict(int)
    for v in cur:
        in_title = grams(v["标题"])
        for t in {t.lower() for t in re.findall(r"#(\S+)", v["话题"])}:
            tagged[(v["平台"], t)] += 1
        for w in in_title:
            if w not in STOP and w not in seeds and not STOP_RE.match(w):
                use[(v["平台"], w)].append(v)
    rows = []
    for (plat, w), vs in use.items():
        auth = {v["作者id"] for v in vs}
        if len(auth) < 3:
            continue
        top = max(vs, key=lambda v: v["赞"])
        rows.append({"平台": plat, "词": w, "作者数": len(auth), "视频数": len(vs), "挂同名话题条数": tagged[(plat, w)], "赞合计": int(sum(v["赞"] for v in vs)),
                     "最高赞": int(top["赞"]), "最早发布": min(v["发布"] for v in vs).strftime("%m-%d %H:%M"),
                     "近48小时条数": sum((now - v["发布"]).total_seconds() <= 172800 for v in vs),
                     "最高赞标题": top["标题"][:40], "链接": top["链接"], "_ids": frozenset(v["id"] for v in vs)})
    # 短词被长词包含、视频又几乎相同的，只留长词
    rows.sort(key=lambda r: (-len(r["词"]), -r["作者数"]))
    keep = []
    for r in rows:
        if not any(r["平台"] == k["平台"] and r["词"] in k["词"] and len(r["_ids"] & k["_ids"]) >= 0.75 * len(r["_ids"]) for k in keep):
            keep.append(r)
    keep.sort(key=lambda r: -r["作者数"] * math.log10(r["赞合计"] + 10))
    for r in keep:
        r.pop("_ids")
    return keep


def write(path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)


def all_topics():
    return list(csv.DictReader((ROOT / "02_题材表.csv").open(encoding="utf-8-sig")))


def topics():
    return [r for r in all_topics() if r["状态"] == "跟踪"]


def radar(vids, run):
    """这一批里 7 天内过了爆款线、又没归进任何题材的片子，每条都要有个判断，免得漏。"""
    path, cols = ROOT / "05_雷达台账.csv", ["日期", "平台", "视频id", "赞", "粉丝", "发出小时", "作者", "标题", "判断", "短语", "B站近三天作者", "备注"]
    book = list(csv.DictReader(path.open(encoding="utf-8-sig"))) if path.exists() else []
    now = max(v["obs"][-1][0] for v in vids)
    book = [r for r in book if (now.date() - dt.date.fromisoformat(r["日期"])).days <= 14]
    done, pats = {r["视频id"] for r in book}, {(t["匹配"], t["排除"]) for t in all_topics()}
    hit = lambda v: any(re.search(a, re.sub(r"\s", "", v["标题"]), re.I) and not (b and re.search(b, v["标题"], re.I)) for a, b in pats)
    for plat in ("抖音", "B站"):
        new = [v for v in vids if v["平台"] == plat and v["id"] not in done and v["发布"] and any(b.startswith(run) for b in v["批次"])
               and age(v, now) <= 168 and v["赞"] >= P["爆点赞"][plat] and not v.get("搬运") and not hit(v)]
        for v in sorted(new, key=lambda v: -v["赞"])[:40]:
            book.append({"日期": f"{now:%Y-%m-%d}", "平台": plat, "视频id": v["id"], "赞": int(v["赞"]), "粉丝": "" if v["粉丝"] is None else int(v["粉丝"]),
                         "发出小时": round(age(v, now)), "作者": v["作者"], "标题": v["标题"][:80]})
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, cols, restval="")
        w.writeheader()
        w.writerows(book)
    todo = [r for r in book if not r.get("判断")]
    for r in todo:
        print(r["平台"], r["视频id"], f"{r['赞']}赞", f"粉{r['粉丝'] or '?'}", f"{r['发出小时']}小时", r["作者"], r["标题"][:50], sep="｜")
    print(f"待判断 {len(todo)} 条 -> {path.name}")


def match(v, t):
    text = re.sub(r"\s", "", v["标题"])  # 有人把标题写成“这 才 叫 斗 诗”
    return v["平台"] == t["平台"] and re.search(t["匹配"], text, re.I) and not (t["排除"] and re.search(t["排除"], text, re.I))


def main():
    vids = load()
    if not vids:
        sys.exit("快照/ 是空的，先跑 python3 脚本/同步.py 取回")
    runs = sorted({b.rsplit("_", 1)[0] for v in vids for b in v["批次"]})
    mark_copies(vids)
    if sys.argv[1:2] == ["雷达"]:
        return radar(vids, sys.argv[2] if len(sys.argv) > 2 else runs[-1])
    if sys.argv[1:2] == ["候选"]:
        run = sys.argv[2] if len(sys.argv) > 2 else runs[-1]
        rows = candidates(vids, run)
        out = ROOT / "打分表" / f"{run}_候选词.csv"
        write(out, rows)
        for r in rows[:60]:
            print(r["平台"], r["词"], f"{r['作者数']}人", f"{r['视频数']}条", f"最高{r['最高赞']}", r["最早发布"], r["最高赞标题"], sep="｜")
        print("->", out.relative_to(ROOT))
    elif sys.argv[1:2] == ["打分"]:
        now = max(v["obs"][-1][0] for v in vids)
        rows, last, lvl = [], searched(), Level(vids, all_topics())
        for t in topics():
            vs = [v for v in vids if match(v, t)]
            # 按这个题材最近一次深挖的时间打分。没搜就拿现在算，会把“没去搜”误判成“没人发”
            at = last.get((t["平台"], t["深挖搜索词"])) or last.get((t["平台"], ""), now)
            r = {"题材": t["题材"], "平台": t["平台"], "分类": t["分类"], "跟法": t["跟法"], "数据截至": f"{at:%Y-%m-%d %H:%M}", **score(vs, at, lvl)}
            if t["不做的原因"]:
                r.update(建议="不跟", 理由=f"{r['理由']}。{t['不做的原因']}")
            rows.append(r)
        advice = {"跟": 0, "改着跟": 1, "可做长线": 2, "盯着": 3, "不跟": 4, "继续看": 5}
        order = {"刚起": 0, "正热": 1, "单号在做": 2, "已挤满": 3, "常青": 4, "在退": 5, "没起量": 6, "样本不足": 7}
        banned = {t["题材"] for t in topics() if t["不做的原因"]}
        rows.sort(key=lambda r: (advice[r["建议"]], r["题材"] in banned, order[r["阶段"]], -(r.get("跟拍水平") or 0) / P["跟拍水平"].get(r["平台"], (0, 1))[1], -(r.get("最快每小时涨赞") or 0)))
        out = ROOT / "打分表" / f"{runs[-1]}_打分.csv"
        write(out, rows)
        import 日报
        last = sorted(f for f in (ROOT / "打分表").glob("*_打分.csv") if f.name < out.name)
        before = list(csv.DictReader(last[-1].open(encoding="utf-8-sig"))) if last else []
        print("->", 日报.build(rows, before, vids, now, runs[-1]).relative_to(ROOT))
        for r in rows:
            print(r["题材"], r["平台"], r["阶段"], r["建议"], r["理由"], sep="｜")
        print("->", out.relative_to(ROOT))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
