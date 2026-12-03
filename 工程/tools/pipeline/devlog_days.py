#!/usr/bin/env python3
"""把 git 提交按「开发日志的一天（早 4 点切）」分组，帮写月度日志用。

只负责"分组"，不负责措辞——日志要写成人话，别抄这个输出。

用法
    & "<python>" 工程\\tools\\pipeline\\devlog_days.py            # 全部
    & "<python>" 工程\\tools\\pipeline\\devlog_days.py 2026-12     # 只看某月
"""

from __future__ import annotations

import collections
import datetime
import subprocess
import sys


def main() -> int:
    month = sys.argv[1] if len(sys.argv) > 1 else ""
    out = subprocess.run(
        ["git", "log", "--reverse", "--date=format:%Y-%m-%d %H:%M", "--pretty=format:%ad|%s"],
        capture_output=True, text=True, encoding="utf-8").stdout

    days: dict[str, list[tuple[str, str]]] = collections.OrderedDict()
    for line in out.splitlines():
        if "|" not in line:
            continue
        ts, subj = line.split("|", 1)
        dt = datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M")
        workday = (dt - datetime.timedelta(hours=4)).date()
        if month and not workday.isoformat().startswith(month):
            continue
        days.setdefault(workday.isoformat(), []).append((dt.strftime("%H:%M"), subj))

    for d, items in days.items():
        print(f"## {d}  ({len(items)})")
        for t, s in items:
            print(f"  {t}  {s}")
    print(f"\n共 {len(days)} 天，{sum(len(v) for v in days.values())} 次提交")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
