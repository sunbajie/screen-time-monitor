# 孩子屏幕使用时间提醒工具

一个运行在 Windows 10 / 11 上的轻量级桌面工具，帮助家长了解孩子使用微信、浏览器的时长。

![Python](https://img.shields.io/badge/Python-3.8+-blue)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-lightgrey)
![License](https://img.shields.io/badge/License-MIT-green)

---

## 功能特点

- 📊 实时显示微信、浏览器的**当日累计使用时间**
- 🎯 只统计**正在操作的前台窗口**，切到后台或最小化不计时
- 🔒 关闭按钮改为最小化，被强杀后**5 秒内自动重启**
- 📝 后台静默记录每日使用时间到 TXT 文件，长期留存
- 🌙 每天 00:00 自动清零，重启不丢失当日数据
- ⚡ 极低资源占用：CPU < 1%，内存 < 20MB

---

## 文件说明

| 文件 | 说明 |
|---|---|
| `screen_time_monitor.py` | 主程序：桌面小窗口，实时显示使用时间 |
| `usage_logger.py` | 日志程序：后台运行，每5分钟将数据写入TXT |
| `setup_task.ps1` | 开机自启配置脚本（PowerShell） |

---

## 快速开始

### 环境要求
- Windows 10 / Windows 11
- Python 3.8+（[下载地址](https://www.python.org/downloads/)，安装时勾选 **Add Python to PATH**）
- 无需安装任何第三方库

### 直接运行
```bash
# 运行主程序（桌面小窗口）
python screen_time_monitor.py

# 运行日志程序（后台无界面）
pythonw usage_logger.py
```

### 打包成 EXE（可选，无需 Python 环境）
```bash
pip install pyinstaller
pyinstaller --noconsole --onefile screen_time_monitor.py
pyinstaller --noconsole --onefile usage_logger.py
```
生成的 EXE 在 `dist/` 文件夹中。

### 设置开机自启（以管理员身份运行 CMD）
```bat
schtasks /create /tn "ScreenTimeMonitor" /tr "\"完整路径\screen_time_monitor.exe\"" /sc onlogon /rl highest /f
schtasks /create /tn "ScreenTimeLogger" /tr "\"完整路径\usage_logger.exe\"" /sc onlogon /rl highest /f
```

---

## 支持的应用

| 类别 | 已支持 |
|---|---|
| 微信 | Weixin.exe / WeChat.exe / WeChatApp.exe |
| 浏览器 | Edge、Chrome、Firefox、360、QQ浏览器、搜狗、Opera、Brave 等 |

在 `screen_time_monitor.py` 顶部的 `MONITORED_APPS` 中可自由添加抖音、B站、游戏平台等。

---

## 数据存储

| 内容 | 路径 |
|---|---|
| 实时数据（JSON） | `%APPDATA%\ScreenTimeMonitor\data.json` |
| 历史记录（TXT） | 桌面 `孩子使用时间记录.txt` |

---

## 彻底卸载

```bat
taskkill /f /im screen_time_monitor.exe
taskkill /f /im usage_logger.exe
schtasks /delete /tn "ScreenTimeMonitor" /f
schtasks /delete /tn "ScreenTimeLogger" /f
```

---

## License

MIT License — 自由使用、修改、分发。
