#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
deploy_cf.py — 把站点发布到 Cloudflare Pages（taisei-reports.pages.dev）。

特性：
  * 只发布站点成品，自动排除 .py / .md / .github / scripts 等源码与配置；
  * 站点内容取自 git origin/main（不碰本地未提交改动）；
  * 走 wrangler pages deploy，无需手写 assets API。

用法：
  python deploy_cf.py                       # 从 origin/main 取站点并发布
  python deploy_cf.py --source <目录>        # 从指定本地目录发布（GitHub token 失效时的备用路径）
  python deploy_cf.py --source <目录> --keep # 发布后保留临时目录（调试用）
"""
import os, sys, shutil, subprocess, tempfile

REPO = r"C:\Users\Admin\.qclaw\workspace\taisei-weekly-reports"
TOKEN_FILE = r"C:\Users\Admin\.qclaw\workspace\.cf_token"
PROJECT = "taisei-reports"
ACCOUNT = "5f9406d19f7770e5aab59105ac1788a7"

# 站点根目录需要保留的内容（其余一律排除）
KEEP_TOP = {
    "index.html", "projects.html", "map.html", "rentmap.html", "indices.html",
    "404.html", "robots.txt", "html2canvas.min.js",
    "reports", "pagefind", "data", "vendor",
}

GIT_ID = ["-c", "user.name=\u5c0f\u867e", "-c", "user.email=xiaoxia@taisei-r.com"]


def run(cmd, cwd=None, env=None, timeout=600, shell=False):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, shell=shell,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.stdout.strip():
        print(r.stdout.strip())
    if r.returncode != 0 and r.stderr.strip():
        print("[stderr]", r.stderr.strip()[:800])
    return r


def main():
    keep = "--keep" in sys.argv
    src_override = None
    if "--source" in sys.argv:
        i = sys.argv.index("--source")
        if i + 1 >= len(sys.argv):
            print("[ERR] --source 后需指定目录")
            sys.exit(1)
        src_override = os.path.abspath(sys.argv[i + 1])
        if not os.path.isdir(src_override):
            print("[ERR] 目录不存在: " + src_override)
            sys.exit(1)
    if not os.path.isfile(TOKEN_FILE):
        print("[ERR] 缺少 token 文件: " + TOKEN_FILE)
        sys.exit(1)

    tmp = tempfile.mkdtemp(prefix="cf_site_")
    use_worktree = src_override is None
    try:
        if src_override:
            print("[1/4] 使用指定源目录: " + src_override)
            # 复制站点文件到临时目录（按白名单），避免改动源目录
            for name in KEEP_TOP:
                s = os.path.join(src_override, name)
                d = os.path.join(tmp, name)
                if os.path.isdir(s):
                    shutil.copytree(s, d)
                elif os.path.isfile(s):
                    shutil.copy2(s, d)
        else:
            print("[1/4] 取出 origin/main 到临时目录 ...")
            r = run(["git", "worktree", "add", "--detach", tmp, "origin/main"], cwd=REPO)
            if r.returncode != 0:
                print("[ERR] 无法创建 worktree")
                sys.exit(1)

        print("[2/4] 过滤非站点文件 ...")
        removed = []
        for name in os.listdir(tmp):
            if name == ".git":
                continue
            if name not in KEEP_TOP:
                p = os.path.join(tmp, name)
                (shutil.rmtree if os.path.isdir(p) else os.remove)(p)
                removed.append(name)
        print("      已排除 %d 项: %s" % (len(removed), ", ".join(sorted(removed)[:12]) + (" ..." if len(removed) > 12 else "")))

        # 统计
        n = sum(len(f) for _, _, f in os.walk(tmp))
        print("      站点文件 %d 个" % n)

        print("[3/4] 上传并部署到 Cloudflare Pages ...")
        env = dict(os.environ)
        env["CLOUDFLARE_API_TOKEN"] = open(TOKEN_FILE, encoding="utf-8").read().strip()
        env["CLOUDFLARE_ACCOUNT_ID"] = ACCOUNT
        # Windows 下 npx 是 .cmd 批处理，必须走 shell 才能找到
        npx = "npx.cmd" if os.name == "nt" else "npx"
        cmd = '%s --yes wrangler@latest pages deploy "%s" --project-name=%s --branch=main --commit-dirty=true' % (
            npx, tmp, PROJECT)
        r = run(cmd, cwd=os.path.dirname(REPO), env=env, timeout=900, shell=True)
        if r.returncode != 0:
            print("[FAIL] 部署失败")
            sys.exit(2)

        print("[4/4] 完成")
        print("      正式地址: https://%s.pages.dev/" % PROJECT)

    finally:
        if use_worktree:
            run(["git", "worktree", "remove", "--force", tmp], cwd=REPO)
            run(["git", "worktree", "prune"], cwd=REPO)
        if keep and os.path.isdir(tmp):
            print("      临时目录保留: " + tmp)
        elif os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
