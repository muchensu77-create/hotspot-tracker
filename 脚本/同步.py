#!/usr/bin/env python3
"""和 GitHub 仓库同步，本地只留脚本、说明和最新日报。

用法：
  python3 同步.py 取回          开工前跑：拉最新内容，把快照、打分表、日报放回本地
  python3 同步.py 发布 [说明]   跑完打分后跑：最新日报写进 README，生成手机看板，上传，核对远端收到后清掉本地数据
"""
import datetime as dt
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ("快照", "打分表", "日报")
BOARD = "https://muchensu77-create.github.io/hotspot-tracker/"
KEEP_DAYS = 14  # 仓库首页那一层只留 14 天，更早的在提交历史里


def git(*args, ok=True):
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if ok and r.returncode:
        sys.exit(f"git {args[0]} 失败，本地数据没有动：\n{r.stderr.strip()}")
    return r.stdout.strip()


def private():
    """文案/ 里有别人作品的简介原文，仓库是私有的才上传。查不到就当成公开。"""
    slug = re.sub(r"^.*github\.com[:/]|\.git$", "", git("remote", "get-url", "origin"))
    r = subprocess.run(["gh", "repo", "view", slug, "--json", "visibility", "--jq", ".visibility"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "PRIVATE"


def size():
    n = sum(f.lstat().st_size for f in ROOT.rglob("*") if f.is_file())
    return f"{n / 1e6:.1f} MB"


def fetch():
    git("sparse-checkout", "disable")
    git("pull", "--rebase", "--autostash", "origin", "main")
    print(f"已取回，快照 {len(list((ROOT / '快照').glob('*.csv')))} 份，本地 {size()}")


def prune():
    limit = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date() - dt.timedelta(days=KEEP_DAYS)
    for d in (*DATA, "文案"):
        for f in (ROOT / d).glob("*"):
            m = re.match(r"(\d{4}-\d\d-\d\d)_\d{4}_", f.name)
            if f.is_file() and m and dt.date.fromisoformat(m[1]) < limit:
                f.unlink()


def board():
    """看板出错不拦日报，网页停在上一次的内容，页头写着更新时间。"""
    try:
        import 看板
        看板.build()
    except Exception as e:
        print(f"看板没更新，日报照常上传：{type(e).__name__} {e}")


def publish(note):
    reports = sorted((ROOT / "日报").glob("*_日报.md"))
    if not reports:
        sys.exit("日报/ 是空的，先跑 同步.py 取回 和 打分.py 打分")
    new = reports[-1]
    run = new.name.removesuffix("_日报.md")
    board()  # 要在清旧快照之前，数字才和日报一致
    prune()
    ok = private()
    skip = ROOT / ".git" / "info" / "exclude"
    rest = [x for x in skip.read_text("utf-8").splitlines() if x != "/文案/"] if skip.exists() else []
    skip.write_text("\n".join(rest + ([] if ok else ["/文案/"])) + "\n", encoding="utf-8")
    links = ("[发布文案参考](文案/发布文案参考.md) · " if ok else "") + f"[使用说明](使用说明.md) · [全部打分](打分表/{run}_打分.csv) · [往期日报](日报)"
    title, _, body = new.read_text("utf-8").rstrip().partition("\n")
    (ROOT / "README.md").write_text(f"{title}\n\n[手机看板]({BOARD})\n{body}\n\n---\n\n{links}\n", encoding="utf-8")
    git("add", "-A")
    if git("status", "--porcelain"):
        git("commit", "-q", "-m", note or f"更新 {run} 日报")
    git("push", "-q", "origin", "HEAD:main")
    head = git("rev-parse", "HEAD")
    if git("ls-remote", "origin", "refs/heads/main").split()[:1] != [head] or git("status", "--porcelain"):
        sys.exit("远端和本地对不上，本地数据没有动")
    clean()
    if not ok:
        print("仓库是公开的，文案/ 没有上传，只留在本地")
    print(f"已上传 {head[:7]}，本地 {size()}\n{git('remote', 'get-url', 'origin').removesuffix('.git')}\n看板 {BOARD}，一两分钟后更新")


def clean():
    """只在远端核对无误后调用。已上传的文件用稀疏检出收起，原始 JSON 不上传，直接删。"""
    shutil.rmtree(ROOT / "快照" / "原始", ignore_errors=True)
    shutil.rmtree(ROOT / "脚本" / "__pycache__", ignore_errors=True)
    git("sparse-checkout", "set", "--no-cone", "/*", *(f"!/{d}/" for d in DATA), "!/文案/*.csv")
    git("fetch", "-q", "--depth", "1", "origin", "main")
    git("reflog", "expire", "--expire=now", "--all")
    git("gc", "-q", "--prune=now")


if __name__ == "__main__":
    if sys.argv[1:2] == ["取回"]:
        fetch()
    elif sys.argv[1:2] == ["发布"]:
        publish(" ".join(sys.argv[2:]))
    else:
        print(__doc__)
