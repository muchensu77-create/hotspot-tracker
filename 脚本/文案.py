#!/usr/bin/env python3
"""把抖音爆款的标题、简介、标签归纳成一页“发布文案参考”，写到 文案/发布文案参考.md，每次覆盖。

用法：python3 文案.py
模型词在 06_模型词表.csv 里加。标题和简介的原文在 文案/*_简介.csv，页面里只放标题、结构和链接。
"""
import csv
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import 打分 as S

ROOT = S.ROOT
COPY = ROOT / "文案"
HOT = 10000  # 高赞线
STORY = re.compile(r"情感|亲情|爱情|妈妈|母亲|父亲|亲人|短片|剧情|故事|治愈|感人|泪目|遗憾|志怪|微电影")
ACTIVITY = re.compile(r"计划|大赛|征稿|浪潮|抖音精选|放映厅|有点儿东西|大赏|挑战|创作工作台|好事成真|万物皆可|扶持|向善|创作者|超创|共创|片场|总动员|趣味互动|去旅行")
TOOL = re.compile(r"即梦|可灵|kling|libtv|seko|oiioii|flova|seedance|seedream|海螺|vidu|剪映|小云雀|sora|veo", re.I)
MAKER = re.compile(r"[「【\[（(]*\s*(?:原创)?(?:全片|本片|本作品|本内容|全部|本视频)[^。\n#]{0,6}?(?:由|使用|用)\s*@?[^。\n#，]{1,18}?(?:制作|生成|创作|提供)[」】\]）)。]*", re.I)
NAMES = re.compile(r"(?:opus|sonnet|haiku|claude|fable|mythos|gpt|gemini|grok|llama|qwen|千问|kimi|deepseek|豆包|seedance|seedream|kling|可灵|veo|sora|混元|glm|海螺|vidu|muse)[\s·-]*(?:\d+(?:\.\d+)?|ada\b|helium|neon|carbon)", re.I)
AI = re.compile(r"AI|人工智能|大模型|GPT|Claude|Opus|Fable|Astra|Gemini|DeepSeek|豆包|即梦|可灵|机器人|智能体|Anthropic|OpenAI", re.I)
REPOST = re.compile(r"cr\s*[:：]|侵删|侵权|原博主|原创\s*@|来源[于@：]|参考来源", re.I)  # 转载别人的，不拿来学标题
NAMED = re.compile(r"claude|opus|sonnet|fable|gpt|astra|gemini|grok|deepseek|豆包|kimi|千问", re.I)
ASK = re.compile(r"[？?]\s*$|评论区|你觉得|你们觉得|投.{0,3}票|留言|聊聊")


def zan(x):
    return f"{x / 1e4:.1f} 万" if x >= 10000 else str(int(x))


def title(desc):
    """抖音把标题和简介连在一起返回。先去掉工具声明和标签，再按换行、空格、句号切出第一段。"""
    t = MAKER.sub("", desc).strip().split("\n")[0].split("#")[0].strip()
    if len(t) > 22:  # 中文后面的空格多半是标题和简介的分界，太靠前的不算
        for m in re.finditer(r"(?<=[\u4e00-\u9fff！？。…!?～】》」])\s+(?=\S)", t):
            if m.start() >= 6:
                t = t[:m.start()]
                break
    if len(t) > 30:
        m = re.match(r".{5,}?[。！？!?…～]+", t)
        t = m[0] if m else t
    return re.sub(r"^[|｜\s，,。]+|[|｜\s，,。]+$", "", t)


def shape(v):
    """简介的结构：标题以外还写了几行、多少字，有没有工具声明，有没有问观众。"""
    body = re.sub(r"#[^\s#@]+|@\S+", "", v["原文"] or v["标题"])
    maker = bool(MAKER.search(body))
    body = MAKER.sub("", body).strip()
    rest = body.replace(v["题"], "", 1).strip(" ，,。|｜\n")
    lines = [x for x in rest.split("\n") if re.search(r"\w", x)]
    return {"行": len(lines), "字": len(re.sub(r"\s", "", rest)), "声明": maker, "问": bool(ASK.search(body[-60:])), "标签": len(v["标"])}


def pattern(t, model):
    if model:
        if re.search(r"对比|PK|VS|大战|挑战|谁(更|跟)", t, re.I): return "几个模型放在一起比"
        if re.search(r"^(我|让|用|一句话|许愿).{0,8}(让|用|给|叫)?", t) and re.search(r"我让|我用|我给|让|用", t[:10]): return "我让某模型做某件事"
        if re.search(r"发布|来了|来袭|降临|上线|新模型|现状|发生了什么", t): return "报消息"
        if re.search(r"实测|测试|评测|体验|案例|多离谱|多强", t): return "实测、案例"
        if re.search(r"做|画|写|拍|复原|反推|猜|手搓|生成|听|跑|造|发现", t): return "模型名加一件做成的具体的事"
        return "其他"
    if re.search(r"《", t): return "《片名》"
    if re.search(r"^(如果|假如|当|要是|“?假如)", t): return "如果、假如、当……"
    if re.search(r"[？?]", t): return "提问"
    if re.search(r"我|妈妈|奶奶|爸|她|他|你", t): return "用片子里的人开口说一句"
    return "一句感悟或形容"


def load():
    vids = [v for v in S.load() if v["平台"] == "抖音" and v["发布"]]
    S.mark_copies(vids)
    raw = {}
    for f in sorted(COPY.glob("*_简介.csv")):
        for r in csv.DictReader(f.open(encoding="utf-8-sig")):
            raw[r["视频id"]] = r
    for v in vids:
        r = raw.get(v["id"], {})
        v["原文"], v["热点"] = r.get("简介原文", ""), re.sub(r"^.{2,4}[：:]", "", r.get("关联热点", ""))
        v["题"] = title(v["原文"] or v["标题"])
        v["标"] = [x for t in v["话题"].split() if (x := t.strip("#、，,"))]
    return vids


def table(head, rows):
    esc = lambda x: str(x).replace("|", "｜").replace("\n", " ")
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(esc, r)) + " |" for r in rows] + [""]


def link_to(v, n=30):
    t = v["题"].replace("[", "（").replace("]", "）")
    return f"[{t[:n]}{'……' if len(t) > n else ''}]({v['链接']})"


def titles(vs, n):
    """超过 30 个字的是没单独写标题，直接从简介写起，字数记成“没写”。"""
    rows = []
    for v in sorted(vs, key=lambda v: -v["赞"])[:n]:
        rows.append([link_to(v), len(v["题"]) if len(v["题"]) <= 30 else "没写", zan(v["赞"]), f"{v['发布']:%m-%d}", zan(v["粉丝"] or 0), " ".join("#" + t for t in v["标"][:5])])
    return table(["标题", "字数", "赞", "发布", "粉丝", "标签"], rows)


def patterns(vs, model):
    g = defaultdict(list)
    for v in vs:
        g[pattern(v["题"], model)].append(v)
    rows = []
    for k, x in sorted(g.items(), key=lambda kv: -sum(v["赞"] >= HOT for v in kv[1])):
        top = max(x, key=lambda v: v["赞"])
        rows.append([k, len(x), sum(v["赞"] >= HOT for v in x), zan(st.median(v["赞"] for v in x)), f"{top['题'][:30]}（{zan(top['赞'])}）"])
    return table(["句式", "搜到", "过万", "中位赞", "赞最高的例子"], rows)


def share(vs, f):
    return f"{sum(map(f, vs)) / len(vs):.0%}" if vs else "没有"


def intro(vs):
    hi, lo = [v for v in vs if v["赞"] >= HOT], [v for v in vs if v["赞"] < HOT]
    rows = []
    for name, f in (("标题以外不写正文", lambda v: v["形"]["字"] < 5), ("写一到两行正文", lambda v: v["形"]["字"] >= 5 and v["形"]["行"] <= 2),
                    ("写三行以上", lambda v: v["形"]["行"] >= 3), ("写了用什么工具做的", lambda v: v["形"]["声明"]), ("结尾问观众或引到评论区", lambda v: v["形"]["问"])):
        rows.append([name, share(hi, f), share(lo, f)])
    rows.append(["标签个数的中位数", *(int(st.median(v["形"]["标签"] for v in x)) if x else "没有" for x in (hi, lo))])
    return table(["", f"过万的 {len(hi)} 条", f"没过万的 {len(lo)} 条"], rows)


def main():
    vids = load()
    if not vids:
        sys.exit("快照/ 是空的，先跑 python3 脚本/同步.py 取回")
    now = max(v["obs"][-1][0] for v in vids)
    vids = [v for v in vids if (now - v["发布"]).days <= 60]
    for v in vids:
        v["形"] = shape(v)
    models = list(csv.DictReader((ROOT / "06_模型词表.csv").open(encoding="utf-8-sig")))
    text = lambda v: (v["原文"] or v["标题"]) + " " + v["话题"]
    days = lambda v: (now - v["发布"]).total_seconds() / 86400

    # 模型词
    rows, info, seen = [], [], set()
    for m in models:
        vs = [v for v in vids if re.search(m["写法"], text(v), re.I)]
        seen |= {v["id"] for v in vs}
        if not vs:
            continue
        new, old = [v for v in vs if days(v) <= 3], [v for v in vs if days(v) > 3]
        n, best, was = sum(v["赞"] >= HOT for v in new), max((v["赞"] for v in new), default=0), max((v["赞"] for v in old), default=0)
        state = "还在涨" if n >= 2 and best >= was * 0.1 else "在降温" if n else "凉了"
        made = max((v["赞"] for v in new if pattern(v["题"], True) != "报消息"), default=0)
        born = m["发布日期"] or f"{min(v['发布'] for v in vs if v['赞'] >= 1000 or v is vs[-1]):%Y-%m-%d} 前后"
        if m["状态"] == "在搜":
            info.append((born[:10], m, state, n, best, made))
        rows.append([m["模型"], born, state, len(vs), len(new), n, zan(best) if new else "没有", zan(made) if made else "没有", zan(was) if old else "没有"])
    info.sort(key=lambda x: x[0], reverse=True)
    rows.sort(key=lambda r: r[1], reverse=True)
    model = [v for v in vids if v["id"] in seen]
    story = [v for v in vids if v["id"] not in seen and v["题"] and not v.get("搬运") and not REPOST.search(text(v)) and days(v) <= 30 and STORY.search(text(v))]
    both = model + story

    known = re.compile("|".join(m["写法"] for m in models), re.I)
    extra = defaultdict(list)
    for v in vids:
        for x in {re.sub(r"[\s·.-]+", "", x.lower().replace("可灵", "kling")) for x in NAMES.findall(text(v)) if not known.search(x)}:
            if days(v) <= 7:
                extra[re.sub(r"^([a-z]+)(\d)(\d)$", r"\1 \2.\3", x)].append(v)
    extra = sorted(((k, x) for k, x in extra.items() if len({v["作者id"] for v in x}) >= 2), key=lambda kv: -max(v["赞"] for v in kv[1]))

    # 标签
    tags = defaultdict(list)
    for v in both:
        for t in {t.lower() for t in v["标"]}:
            tags[t].append(v)
    spell = {t: Counter(x for v in vs for x in v["标"] if x.lower() == t).most_common(1)[0][0] for t, vs in tags.items()}
    kind = lambda t: "平台活动" if ACTIVITY.search(t) else "模型和工具" if known.search(t) or TOOL.search(t) or re.search(r"claude|gpt|openai|opus|gemini|deepseek|anthropic", t, re.I) else "题材"
    board = {"模型和工具": [], "平台活动": [], "题材": []}
    for t, vs in tags.items():
        week = [v for v in vs if days(v) <= 7]
        board[kind(t)].append((sum(v["赞"] >= HOT for v in week), len(vs), t, max((v["赞"] for v in week), default=0)))
    for k in board:
        board[k].sort(reverse=True)

    # 关联热点和热榜
    link = defaultdict(list)
    for v in vids:
        if v["热点"] and days(v) <= 7:
            link[v["热点"]].append(v)
    link = sorted(((k, x) for k, x in link.items() if AI.search(k)), key=lambda kv: (-len(kv[1]), -max(v["赞"] for v in kv[1])))
    boards = sorted(COPY.glob("*_热榜.csv"))
    hot = [r for r in csv.DictReader(boards[-1].open(encoding="utf-8-sig")) if r["榜"] in ("热榜", "上升")] if boards else []

    good = [v for v in both if v["赞"] >= HOT and v["题"]]
    lens = [len(v["题"]) for v in good if len(v["题"]) <= 30]
    rising = [x for x in info if x[2] == "还在涨"]
    out = [f"# 发布文案参考 {now:%Y-%m-%d %H:%M}（北京时间）", "", "## 先看这几条", ""]
    if rising:
        b = rising[0]
        out.append(f"- 标题里的模型词先用 {b[1]['模型']}：近三天发的作品有 {b[3]} 条过 1 万赞，最高 {zan(b[4])}；去掉报消息的，最高 {zan(b[5])}。片子真用过才能写。")
    elif info:
        out.append(f"- 没有哪个模型词还在涨。最新的是 {info[0][1]['模型']}，{info[0][2]}，近三天 {info[0][3]} 条过 1 万赞。")
    if link:
        out.append("- 发布页“关联热点”可以搜：" + "、".join(f"{k}（{len(x)} 条作品挂着）" for k, x in link[:3]) + "。只选和片子内容对得上的。")
    act = [f"#{spell[t]}（{n} 条）" for n, _, t, _ in board["平台活动"] if n][:4]
    out.append("- 近 7 天还有过万新作品在带的活动标签：" + ("、".join(act) or "没有") + "。带之前看清活动要求，工具类的要真用了那个工具。")
    if lens:
        out.append(f"- 标题按 20 个字以内写，字母、数字、标点都算。过万作品的标题中位 {int(st.median(lens))} 个字，{sum(n <= 20 for n in lens) / len(lens):.0%} 没超过 20。另有 {len(good) - len(lens)} 条没单独写标题。")
    out += ["", "## 模型词", ""] + table(["模型", "发布或最早的作品", "现在", "搜到", "近三天发的", "其中过万", "近三天最高", "不算报消息的最高", "更早的最高"], rows)
    out += ["“还在涨”是近三天发的作品有两条以上过 1 万赞，而且最高的到了以前最高的一成。只有一条过万，或者不到一成，算“在降温”；没有过万的算“凉了”。", ""]
    if extra:
        out += ["词表里还没收、近 7 天有两个以上作者在写的：" + "、".join(f"{k}（{len(x)} 条，最高 {zan(max(v['赞'] for v in x))}）" for k, x in extra[:8]) + "。", ""]
    for name, vs, is_model in (("标题里带模型名的", [v for v in model if NAMED.search(v["题"]) and not REPOST.search(text(v))], True), ("AI 故事和情感短片", story, False)):
        out += [f"## 标题：{name}", ""] + titles(vs, 12) + patterns(vs, is_model)
        out += [f"## 简介：{name}", ""] + intro([v for v in vs if v["原文"]])
        pick = sorted((v for v in vs if v["原文"] and v["形"]["字"] >= 15 and v["赞"] >= HOT), key=lambda v: -v["赞"])[:4]
        if pick:
            out += ["可以点开看的例子：", ""] + [
                f"- {link_to(v, 24)}，{zan(v['赞'])}赞：标题后面写了 {max(v['形']['行'], 1)} 行 {v['形']['字']} 字，" + ("写了" if v["形"]["声明"] else "没写") + "制作工具，" + ("结尾问观众" if v["形"]["问"] else "没问观众") + f"，{v['形']['标签']} 个标签" for v in pick] + [""]
    out += ["## 标签", ""]
    for k, x in board.items():
        out += [f"**{k}**", ""] + table(["标签", "带它的作品", "近 7 天过万的", "近 7 天最高赞"], [["#" + spell[t], a, n, zan(b) if b else "没有新作品"] for n, a, t, b in x[:10]])
    out += ["## 热榜里和 AI 有关的", ""]
    near = [r for r in hot if AI.search(r["词条"])]
    if hot:
        out += [f"{hot[0]['抓取时间']} 抓的 {len(hot)} 条里有 {len(near)} 条。", ""] + (table(["榜", "名次", "词条", "热度"], [[r["榜"], r["名次"], r["词条"], r["热度"] or "没给"] for r in near]) if near else [])
    if link:
        out += ["搜到的作品实际挂着的热点，不在前 50 名的也算：", ""] + table(["热点", "挂着的作品", "其中最高赞"], [[k, len(x), zan(max(v["赞"] for v in x))] for k, x in link[:8]])
    miss = sum(1 for v in both if not v["原文"])
    out += ["## 口径", "", f"简介或标签带模型名的 {len(model)} 条，故事和情感短片 {len(story)} 条，都来自抖音搜索默认排序，偏向出成绩的作品。标题是从简介里切出来的，可能多切或少切几个字。"
            + (f"其中 {miss} 条是早先采的，没存分行，不进简介那两张表。" if miss else "") + "高赞和句式一起出现，不等于句式带来了高赞。", ""]
    COPY.mkdir(exist_ok=True)
    p = COPY / "发布文案参考.md"
    p.write_text("\n".join(out), encoding="utf-8")
    print("->", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
