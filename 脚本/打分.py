#!/usr/bin/env python3
"""读快照，找候选词，给题材打分。

用法：
  python3 打分.py 候选 [批次号]   从最近一批快照里找多个作者同时在用的词，写到 打分表/
  python3 打分.py 打分            按 02_题材表.csv 给每个题材打分，写到 打分表/，并生成日报草稿
"""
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


def load(files=None):
    """按平台+视频 id 合并多次快照。obs 是 [(抓取时间, 赞)]。"""
    vids = {}
    for f in sorted(files or (ROOT / "快照").glob("*.csv")):
        for r in csv.DictReader(f.open(encoding="utf-8-sig")):
            if num(r["赞"]) is None:
                continue
            k = (r["平台"], r["视频id"])
            v = vids.setdefault(k, {"平台": r["平台"], "id": r["视频id"], "obs": [], "词": set(), "批次": set(), "筛选": set()})
            v["obs"].append((ptime(r["抓取时间"]), num(r["赞"])))
            v["词"].add(r["关键词"])
            v["批次"].add(f.stem)
            v["筛选"].add(r["筛选"])
            new = dict(标题=r["标题"], 话题=r["话题"], 作者=r["作者"], 作者id=r["作者id"] or r["作者"], 粉丝=num(r["粉丝数"]),
                       发布=ptime(r["发布时间"]) if r["发布时间"] else None, 时长=r["时长秒"], 屏=r["横竖屏"], 链接=r["链接"],
                       播放=num(r.get("播放")), 转=num(r.get("转")), 藏=num(r.get("藏")), 投币=num(r.get("投币")))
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
            t = ptime(r["抓取时间"])
            for k in ((r["平台"], r["关键词"]), (r["平台"], "")):
                last[k] = max(last.get(k, t), t)
    return last


def curve(hours, tau):
    return 1 - math.exp(-max(hours, 0.5) / tau)


def hourly(v, now):
    """两次快照隔 3 小时以上就相减，否则用赞数除以发布时长。"""
    t1, l1 = v["obs"][-1]
    for t0, l0 in reversed(v["obs"][:-1]):
        h = (t1 - t0).total_seconds() / 3600
        if h >= 3:
            return (l1 - l0) / h, "实测"
    return l1 / max((t1 - v["发布"]).total_seconds() / 3600, 1), "估算"


def score(vids, now, p=P):
    """给一个题材（同一平台的一组视频）打分。now 之后发布的视频不参与。"""
    vs = sorted((v for v in vids if v["发布"] and v["发布"] <= now), key=lambda v: v["发布"])
    out = {"视频数": len(vs), "作者数": len({v["作者id"] for v in vs})}
    if len(vs) < 3 and not any(v["赞"] >= p["爆点赞"][v["平台"]] / 5 for v in vs):
        return {**out, "阶段": "样本不足", "建议": "继续看", "理由": f"只搜到 {len(vs)} 条，都没起量"}
    plat, win, tau = vs[0]["平台"], p["窗口小时"], p["涨赞曲线小时"]
    age = lambda v: (now - v["发布"]).total_seconds() / 3600
    for v in vs:
        v["每小时"], v["算法"] = hourly(v, now)
        v["预计赞"] = v["赞"] / curve(age(v), tau) if age(v) >= 3 else v["赞"]
    hot_like, hot_rate = p["爆点赞"][plat], p["爆点每小时赞"][plat]
    hits = [v for v in vs if v["赞"] >= hot_like]
    recent = [v for v in vs if age(v) <= win]
    rec_auth = {v["作者id"] for v in recent}
    small = [v for v in vs if v["粉丝"] is not None and v["粉丝"] < p["小号粉丝上限"]]
    small_old = [v for v in small if age(v) >= 12]
    med = statistics.median(v["赞"] for v in small_old) if len(small_old) >= p["小号样本下限"] else None
    perday = defaultdict(int)
    for v in vs:
        perday[v["发布"].date()] += 1
    days7 = [(now.date() - dt.timedelta(days=i)) for i in range(6, -1, -1)]
    weeks = {v["发布"].isocalendar()[:2] for v in hits}
    span = (vs[-1]["发布"] - vs[0]["发布"]).days
    wide = [v for v in vs if "综合" in v.get("筛选", ())] or vs  # 一周内的搜索只有新片，不能拿来算新片占比
    in7 = sum(age(v) <= 168 for v in wide) / len(wide)
    out.update({
        "近7天每天新增": " ".join(str(perday[d]) for d in days7), "近48小时新作者": len(rec_auth),
        "最高赞": int(max(v["赞"] for v in vs)),
        "小号条数": len(small), "小号中位赞": int(med) if med is not None else "",
        "小号最高赞": int(max((v["赞"] for v in small), default=0)) if small else "",
        "小号过万条数": sum(v["赞"] >= 10000 for v in small) if small else "",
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
    follow = []
    if start:
        # 跟拍：起点之后、不是原创号发的、发出满 12 小时的
        follow = [v for v in vs if v["发布"] > start["发布"] and v["作者id"] != start["作者id"] and age(v) >= 12]
        if follow:
            out.update({"跟拍条数": len(follow), "跟拍过千条数": sum(v["赞"] >= p["跟拍过线赞"] for v in follow),
                        "跟拍中位赞": int(statistics.median(v["赞"] for v in follow))})
    # 现在跟还行不行，只看最近发的跟拍（发出 12 小时到 12+窗口小时）；不够 5 条才用全部
    fresh = [v for v in follow if age(v) <= win + 12]
    use, word = (fresh, "最近两天的跟拍") if len(fresh) >= p["小号样本下限"] else (follow, "跟拍")
    ok = sum(v["赞"] >= p["跟拍过线赞"] for v in use)
    rate = ok / len(use) if len(use) >= p["小号样本下限"] else None
    if len(fresh) >= p["小号样本下限"]:
        out.update({"最近跟拍条数": len(fresh), "最近跟拍过千条数": ok})
    top = max(recent, key=lambda v: v["每小时"], default=None)
    if top:
        out.update({"最快每小时涨赞": int(top["每小时"]), "涨赞算法": top["算法"], "最快一条": top["链接"],
                    "最快作者": top["作者"], "最快标题": top["标题"][:40]})
    best = sorted(vs, key=lambda v: -v["赞"])[:5]
    secs = [int(v["时长"]) for v in best if str(v["时长"]).isdigit()]
    out["头部时长"] = "、".join(f"{x // 60}:{x % 60:02d}" for x in secs)
    peak = max((v["预计赞"] for v in vs), default=0)
    rec_best = max((v["预计赞"] for v in recent), default=0)
    out["近48小时头部比峰值"] = round(rec_best / peak, 2) if peak else ""
    other_hot = [v for v in recent if start and v["作者id"] != start["作者id"] and v["每小时"] >= hot_rate and v["赞"] >= hot_like / 2]

    def done(stage, advice, why):
        return {**out, "阶段": stage, "建议": advice, "理由": why}

    tough = (med is not None and med < p["小号中位赞下限"]) or (rate is not None and rate < p["跟拍过千比例下限"])
    hard = ""
    if rate is not None:
        hard = f"{word} {len(use)} 条里 {ok} 条过 {p['跟拍过线赞']} 赞"
    if span >= p["常青跨度天"] and len(weeks) >= p["常青周数"] and in7 <= p["常青近7天占比上限"]:
        week_best = max((v["赞"] for v in vs if age(v) <= 168), default=0)
        why = f"跨 {span} 天，{len(weeks)} 个不同的周出过爆款，近 7 天最好的一条 {int(week_best)} 赞"
        return done("常青", "可做长线", why + (f"；{hard}" if hard else ""))
    rising = [v for v in recent if v["每小时"] >= hot_rate and v["赞"] >= hot_like / 5]
    if not hits and not rising:
        return done("没起量", "不跟", f"没有一条到 {hot_like} 赞")
    if not hits:
        return done("刚起", "盯着", f"{rising[0]['作者']} 每小时涨 {int(rising[0]['每小时'])} 赞，还没到爆点线")
    since = (now - start["发布"]).total_seconds() / 3600
    wave = {v["作者id"] for v in vs if v["发布"] >= start["发布"] and age(v) <= 168}
    if len(wave) == 1 and len(vs) > 1:
        return done("单号在做", "盯着", f"近 7 天只有 {start['作者']} 一个号在发，还没人跟")
    crowded = len(wave) >= p["挤满作者数"]
    others = [v for v in recent if v["作者id"] != start["作者id"] and v["赞"] >= hot_like]
    # 人还少、近 48 小时别人的新片也过了爆款线，就不算在退（头一条特别高时比例会失真）
    if since > win and rec_best <= peak * p["在退比例"] and (crowded or not others):
        ratio = f"{rec_best / peak:.0%}" if rec_best >= peak * 0.01 else "不到 1%"
        why = f"近 {win} 小时最好的一条只有峰值的 {ratio}".replace("只有峰值的 不到", "不到峰值的") if recent else f"近 {win} 小时没搜到新片"
        return done("在退", "不跟", why + (f"，{hard}" if hard else ""))
    if crowded:
        why = f"近 7 天已有 {len(wave)} 个作者" + (f"，{hard}" if hard else "")
        if other_hot and not tough:
            return done("已挤满", "改着跟", why + f"；近 48 小时 {max(other_hot, key=lambda v: v['每小时'])['作者']} 还在起量")
        return done("已挤满", "不跟", why)
    if since <= win:
        if len(wave) >= p["报警作者数"]:
            why = f"起点距今 {since:.0f} 小时，已有 {len(wave)} 个作者"
            if rate is None:
                return done("刚起", "改着跟", why + "，跟拍还太少，看不出普通号跟不跟得动")
            return done("刚起", "改着跟" if tough else "跟", why + f"，{hard}")
        return done("刚起", "盯着", f"起点距今 {since:.0f} 小时，只有 1 个作者，还没人跟")
    why = f"起点距今 {since / 24:.1f} 天，{len(wave)} 个作者" + (f"，{hard}" if hard else "，跟拍还太少，看不出普通号跟不跟得动")
    return done("正热", "改着跟" if tough or rate is None else "跟", why)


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


def topics():
    return [r for r in csv.DictReader((ROOT / "02_题材表.csv").open(encoding="utf-8-sig")) if r["状态"] == "跟踪"]


def match(v, t):
    text = re.sub(r"\s", "", v["标题"])  # 有人把标题写成“这 才 叫 斗 诗”
    return v["平台"] == t["平台"] and re.search(t["匹配"], text, re.I) and not (t["排除"] and re.search(t["排除"], text, re.I))


def main():
    vids = load()
    if not vids:
        sys.exit("快照/ 是空的，先跑 python3 脚本/同步.py 取回")
    runs = sorted({b.rsplit("_", 1)[0] for v in vids for b in v["批次"]})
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
        rows, last = [], searched()
        for t in topics():
            vs = [v for v in vids if match(v, t)]
            # 按这个题材最近一次深挖的时间打分。没搜就拿现在算，会把“没去搜”误判成“没人发”
            at = last.get((t["平台"], t["深挖搜索词"])) or last.get((t["平台"], ""), now)
            r = {"题材": t["题材"], "平台": t["平台"], "分类": t["分类"], "跟法": t["跟法"], "数据截至": f"{at:%Y-%m-%d %H:%M}", **score(vs, at)}
            if t["不做的原因"]:
                r.update(建议="不跟", 理由=f"{r['理由']}。{t['不做的原因']}")
            rows.append(r)
        advice = {"跟": 0, "改着跟": 1, "可做长线": 2, "盯着": 3, "不跟": 4, "继续看": 5}
        order = {"刚起": 0, "正热": 1, "单号在做": 2, "已挤满": 3, "常青": 4, "在退": 5, "没起量": 6, "样本不足": 7}
        banned = {t["题材"] for t in topics() if t["不做的原因"]}
        rows.sort(key=lambda r: (advice[r["建议"]], r["题材"] in banned, order[r["阶段"]], -(r.get("最快每小时涨赞") or 0)))
        out = ROOT / "打分表" / f"{runs[-1]}_打分.csv"
        write(out, rows)
        import 日报
        print("->", 日报.build(rows, vids, now, runs[-1]).relative_to(ROOT))
        for r in rows:
            print(r["题材"], r["平台"], r["阶段"], r["建议"], r["理由"], sep="｜")
        print("->", out.relative_to(ROOT))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
