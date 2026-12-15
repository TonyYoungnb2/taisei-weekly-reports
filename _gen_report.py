# -*- coding: utf-8 -*-
"""生成 2026-12-14 上旬号报告页 + 重建首页（不推送）。"""
import io, os, re, sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import generate_weekly as gw

DATE = "2026-12-14"
FOLDER = os.path.join(BASE, "reports", DATE)
os.makedirs(FOLDER, exist_ok=True)

html = gw.build_report_html(dt=datetime(2026, 12, 14))

# 本期实际素材覆盖 12/1–12/13（自动区间为 12/1–12/15），统一修正
n = html.count("2026年12月15日")
html = html.replace("2026年12月15日", "2026年12月13日")
print("日期范围替换: %d 处 (12/15 -> 12/13)" % n)

with io.open(os.path.join(FOLDER, "report.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("written:", os.path.join(FOLDER, "report.html"), len(html), "chars")

# 重建首页（扫描全部 reports）
folders = []
reports_root = os.path.join(BASE, "reports")
for name in os.listdir(reports_root):
    if re.match(r"\d{4}-\d{2}-\d{2}$", name) and \
       os.path.isfile(os.path.join(reports_root, name, "report.html")):
        try:
            dt = datetime.strptime(name, "%Y-%m-%d")
            folders.append({"folder": name,
                            "date_str": dt.strftime("%Y年%m月%d日"),
                            "week_num": dt.isocalendar()[1], "sort_key": dt})
        except Exception:
            pass
folders.sort(key=lambda x: x["sort_key"], reverse=True)
index_html = gw.build_index_html(folders)
with io.open(os.path.join(BASE, "index.html"), "w", encoding="utf-8") as f:
    f.write(index_html)
print("written: index.html (%d 期)" % len(folders))
