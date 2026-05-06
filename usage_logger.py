#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用时间日志记录器
==================
后台静默运行，无任何界面窗口。
每隔 5 分钟读取计时程序的 JSON 数据，将当日累计时间追加/更新到 TXT 文件。
TXT 文件每天一行，长期累积，方便家长查看历史记录。

运行方式（无黑色命令行窗口）：
  pythonw "usage_logger.py"

依赖：仅 Python 标准库，无需安装额外包
"""

import json
import os
import time
from datetime import date
from pathlib import Path

# ─────────────────────────────────────────────────────────────
# 配置区域
# ─────────────────────────────────────────────────────────────

# 读取第一个程序写入的 JSON 数据文件（路径需与 screen_time_monitor.py 一致）
DATA_FILE: Path = (
    Path(os.environ.get("APPDATA", ".")) / "ScreenTimeMonitor" / "data.json"
)

# TXT 日志输出路径（默认放在桌面，方便查看）
LOG_FILE: Path = Path(os.path.expanduser("~")) / "Desktop" / "孩子使用时间记录.txt"

# 更新间隔（秒）：每 5 分钟读一次数据、更新一次 TXT
UPDATE_INTERVAL: int = 300

# ─────────────────────────────────────────────────────────────
# 核心逻辑
# ─────────────────────────────────────────────────────────────

def fmt(seconds: int) -> str:
    """秒数转 HH:MM:SS"""
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def read_json() -> dict:
    """读取计时器 JSON 文件"""
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def build_line(data: dict) -> str:
    """
    根据 JSON 数据构造当天的日志行，格式示例：
    2026-05-06  微信: 01:25:36  浏览器: 02:10:05
    """
    record_date = data.get("date", date.today().isoformat())
    seconds     = data.get("seconds", {})

    parts = [record_date]
    for app_name, secs in seconds.items():
        parts.append(f"{app_name}: {fmt(int(secs))}")

    return "    ".join(parts)


def update_log(data: dict) -> None:
    """
    将今日数据写入 TXT 文件：
    - 若今天的行已存在 → 原地更新（累计时间持续增加）
    - 若今天的行不存在 → 末尾追加新行
    """
    record_date = data.get("date", "")
    if not record_date:
        return

    new_line = build_line(data)

    # 读取现有内容
    lines: list[str] = []
    if LOG_FILE.exists():
        with open(LOG_FILE, encoding="utf-8") as f:
            lines = f.readlines()

    # 在已有行中查找当天记录并更新
    updated = False
    for i, line in enumerate(lines):
        if line.startswith(record_date):
            lines[i] = new_line + "\n"
            updated = True
            break

    # 没有当天记录则追加
    if not updated:
        # 首次创建文件时加上标题行
        if not lines:
            lines.append("日期            微信              浏览器\n")
            lines.append("─" * 52 + "\n")
        lines.append(new_line + "\n")

    # 写回文件
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main() -> None:
    """主循环：每 5 分钟执行一次读取与写入"""
    while True:
        data = read_json()
        # 只处理当天数据（防止第一个程序未运行时读到旧数据）
        if data.get("date") == date.today().isoformat():
            update_log(data)
        time.sleep(UPDATE_INTERVAL)


if __name__ == "__main__":
    main()
