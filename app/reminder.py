# -*- coding: utf-8 -*-
"""截止提醒：启动后与运行中定期检查已参赛比赛截止时间，
7 天内截止时发 Windows Toast 通知；失败静默降级（应用内仍有角标）。"""
import ctypes
import json
import subprocess
import time
from pathlib import Path

import kaggle_backend as kb

REMINDER_STATE = Path.home() / ".kaggle_buddy" / "reminders.json"
WARN_DAYS = 7
CHECK_INTERVAL = 3600 * 6  # 每 6 小时检查一次


def _load_state():
    try:
        return json.loads(REMINDER_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(st):
    try:
        REMINDER_STATE.parent.mkdir(parents=True, exist_ok=True)
        REMINDER_STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def toast_windows(title, body):
    """Windows 10/11 原生 toast。优先 PowerShell ToastNotification，
    失败降级 MessageBox（不弹窗打断，仅作记录）。"""
    try:
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
            "ContentType = WindowsRuntime] | Out-Null;"
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, "
            "ContentType = WindowsRuntime] | Out-Null;"
            f"$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
            "ToastTemplateType]::ToastText02);"
        )
        # 更简单可靠的方式： burnttoast 不一定装了，用 Template
        script = r'''
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastText02"><text id="1">' + "%s" + '</text><text id="2">' + "%s" + '</text></binding></visual></toast>')
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("Kaggle Chinese Buddy").Show($toast)
''' % (title.replace('"', "'"), body.replace('"', "'"))
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, timeout=30, creationflags=0x08000000)
        return True
    except Exception as e:
        kb.log(f"toast failed: {e}")
        return False


def check_once():
    """检查一轮：对 7 天内截止且未提醒过的比赛发通知。返回新提醒数"""
    try:
        data = kb.entered_deadlines()
    except Exception as e:
        kb.log(f"reminder check failed: {e}")
        return 0
    now = time.time()
    state = _load_state()
    fired = 0
    for item in data.get("items", []):
        dl_ts = item["deadlineTs"]
        days_left = (dl_ts - now) / 86400
        if days_left > WARN_DAYS or days_left < 0:
            continue
        # 按截止日+天数分档去重：<=1天/<=3天/<=7天 各提一次
        level = 1 if days_left <= 1 else (3 if days_left <= 3 else 7)
        key = f"{item['ref']}_{level}"
        if state.get(key):
            continue
        days_txt = f"{days_left:.1f} 天" if days_left > 1 else "不足 24 小时"
        body = f"「{item['title']}」将于 {days_txt}后截止（{item['deadline'][:16]}）"
        toast_windows("Kaggle 比赛截止提醒", body)
        state[key] = int(now)
        fired += 1
        kb.log(f"reminder fired: {key} {body}")
    if fired:
        _save_state(state)
    return fired


def start_background():
    """后台线程：启动先查一次，然后每 6 小时一次"""

    def _loop():
        time.sleep(20)  # 等应用窗口先起来
        check_once()
        while True:
            time.sleep(CHECK_INTERVAL)
            check_once()

    import threading
    threading.Thread(target=_loop, daemon=True).start()
