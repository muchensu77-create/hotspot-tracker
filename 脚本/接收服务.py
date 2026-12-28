#!/usr/bin/env python3
"""只监听 127.0.0.1 的接收服务：把页面表单发来的搜索结果存成快照。空闲 30 分钟自动退出。

用法：
  python3 接收服务.py             启动后打印一行地址，填进采集脚本的 __ADDR__
  python3 接收服务.py 重建 批次号   用 快照/原始/ 里的 JSON 重新生成这一批的 CSV
"""
import csv
import datetime as dt
import hashlib
import html
import json
import re
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / "快照"
COPY = ROOT / "文案"
CN = dt.timezone(dt.timedelta(hours=8))
IDLE = 30 * 60
MAX_BODY = 8 * 1024 * 1024
FIELDS = ["抓取时间", "平台", "关键词", "筛选", "排名", "视频id", "标题", "话题", "作者", "作者id", "粉丝数",
          "发布时间", "时长秒", "横竖屏", "播放", "赞", "藏", "评", "转", "弹幕", "投币", "AI声明", "链接"]
last = [time.time()]


def parse_pub(text, now):
    """小红书卡片只给“3天前”“12-19”这类文字，换算成日期；认不出就留空。"""
    text = (text or "").strip()
    if m := re.match(r"(\d+)\s*分钟前", text):
        return now - dt.timedelta(minutes=int(m[1]))
    if m := re.match(r"(\d+)\s*小时前", text):
        return now - dt.timedelta(hours=int(m[1]) + 0.5)
    if m := re.match(r"(\d+)\s*天前", text):
        return now - dt.timedelta(days=int(m[1]) + 0.5)  # “2天前”指 48 到 72 小时前，取中点
    if m := re.match(r"(今天|昨天)\s*(\d+):(\d+)", text):
        d = now - dt.timedelta(days=1 if m[1] == "昨天" else 0)
        return d.replace(hour=int(m[2]), minute=int(m[3]), second=0)
    if m := re.match(r"(\d{4})-(\d+)-(\d+)", text):
        return dt.datetime(int(m[1]), int(m[2]), int(m[3]), 12, tzinfo=CN)
    if m := re.match(r"(\d+)-(\d+)$", text):
        d = dt.datetime(now.year, int(m[1]), int(m[2]), 12, tzinfo=CN)
        return d if d <= now + dt.timedelta(days=1) else d.replace(year=now.year - 1)
    return None


def xhs_time(note_id, label):
    """小红书笔记 id 前 8 位是十六进制时间戳。落在卡片标注的那一天里就用它，对不上说明是旧草稿，用标注。"""
    try:
        t = dt.datetime.fromtimestamp(int(note_id[:8], 16), CN)
    except (ValueError, OverflowError, OSError):
        return label
    return t if label and abs(t - label) <= dt.timedelta(hours=13) else label


def append(out, head, rows):
    out.parent.mkdir(exist_ok=True)
    new = not out.exists()
    with out.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f)
        w.writerows(([head] if new else []) + rows)
    return f"{len(rows)} 条 -> {out.name}"


def save(p, write_raw=True):
    run = re.sub(r"[^\w-]", "", str(p["run"]))[:40]
    plat = p["platform"] if p["platform"] in ("抖音", "小红书", "B站") else "其他"
    now = dt.datetime.fromtimestamp(int(p["captured"]), CN)
    tag = hashlib.md5(f'{p["keyword"]}|{p["filter"]}'.encode()).hexdigest()[:6]
    kw = re.sub(r"[^\w]", "_", p["keyword"])[:20]
    if write_raw:
        raw = SNAP / "原始" / run
        raw.mkdir(parents=True, exist_ok=True)
        (raw / f"{plat}_{kw}_{tag}.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    if p["platform"] in ("抖音热榜", "微博热榜"):
        return append(COPY / f"{run}_热榜.csv", ["抓取时间", "榜", "名次", "词条", "热度", "上榜时间"], [
            [now.strftime("%Y-%m-%d %H:%M"), i["list"], i["rank"], i["word"], i["heat"],
             dt.datetime.fromtimestamp(i["ct"], CN).strftime("%Y-%m-%d %H:%M") if i.get("ct") else ""] for i in p["items"]])
    if plat == "抖音":  # 快照里的标题把换行压掉了，写文案要看分行，所以另存一份原文
        append(COPY / f"{run}_简介.csv", ["视频id", "关联热点", "简介原文"], [[i["id"], i.get("hot", ""), i.get("desc") or ""] for i in p["items"]])
    out = SNAP / f"{run}_{plat}.csv"
    new = not out.exists()
    with out.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        for i in p["items"]:
            pub = dt.datetime.fromtimestamp(i["ct"], CN) if i.get("ct") else parse_pub(i.get("pub"), now)
            if plat == "小红书" and ":" not in (i.get("pub") or ""):
                pub = xhs_time(str(i["id"]), pub)
            wd, ht = i.get("w") or 0, i.get("h") or 0
            url = {"抖音": "https://www.douyin.com/video/", "小红书": "https://www.xiaohongshu.com/explore/",
                   "B站": "https://www.bilibili.com/video/"}.get(plat, "") + str(i["id"])
            if i.get("xsec"):  # 小红书不带这个参数会打开 404
                url += f"?xsec_token={i['xsec']}&xsec_source=pc_search"
            w.writerow({
                "抓取时间": now.strftime("%Y-%m-%d %H:%M"), "平台": plat, "关键词": p["keyword"], "筛选": p["filter"],
                "排名": i.get("rank"), "视频id": i["id"], "标题": re.sub(r"\s+", " ", html.unescape(i.get("desc") or "")),
                "话题": " ".join("#" + t for t in i.get("tags") or []), "作者": i.get("author"), "作者id": i.get("uid"),
                "粉丝数": i.get("fans"), "发布时间": pub.strftime("%Y-%m-%d %H:%M") if pub else "",
                "时长秒": i.get("dur"), "横竖屏": ("横" if wd > ht else "竖") if wd and ht else "",
                "播放": i.get("play"), "弹幕": i.get("danmaku"), "投币": i.get("coin"),
                "赞": i.get("digg"), "藏": i.get("collect"), "评": i.get("comment"), "转": i.get("share"),
                "AI声明": i.get("ai", ""), "链接": url})
    return f"{plat} {p['keyword']}（{p['filter']}）{len(p['items'])} 条 -> {out.name}"


def rebuild(run):
    files = sorted((SNAP / "原始" / run).glob("*.json"), key=lambda x: json.loads(x.read_text("utf-8"))["captured"])
    for old in [*SNAP.glob(f"{run}_*.csv"), *COPY.glob(f"{run}_*.csv")]:
        old.unlink()
    for x in files:
        print(save(json.loads(x.read_text("utf-8")), write_raw=False))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "重建":
        return rebuild(sys.argv[2])
    token = secrets.token_hex(8)

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if self.path != f"/{token}" or n > MAX_BODY:
                self.send_error(404)
                return
            body = self.rfile.read(n).decode("utf-8")
            try:
                msg = save(json.loads(body.split("=", 1)[1]))
            except (ValueError, KeyError, IndexError, TypeError) as e:
                msg = f"格式不对，没有存：{e!r}"
            print(msg, flush=True)
            last[0] = time.time()
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    print(f"http://127.0.0.1:{srv.server_port}/{token}", flush=True)

    def watch():
        while time.time() - last[0] < IDLE:
            time.sleep(10)
        srv.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
