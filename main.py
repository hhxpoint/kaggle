# -*- coding: utf-8 -*-
"""Kaggle 中文伴侣：内置 HTTP 服务 + Edge App 模式窗口
v2: Notebook 代码入口 / 异步下载 / Win32 文件对话框 / 截止提醒 / 单实例 / 日志"""
import ctypes
import json
import os
import sys
import threading
import time
import urllib.request as ur
import webbrowser
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))

import kaggle_backend as kb
import reminder
import translator
from bottle import Bottle, request, response, static_file

ROOT = Path(__file__).parent
PORT = 18100
app = Bottle()


def j(data):
    response.content_type = "application/json; charset=utf-8"
    return json.dumps(data, ensure_ascii=False)


@app.route("/")
@app.route("/index.html")
def index():
    return static_file("index.html", root=str(ROOT / "assets"))


@app.route("/assets/<name>")
def assets(name):
    return static_file(name, root=str(ROOT / "assets"))


@app.route("/api/<fn>", method="POST")
def api(fn):
    try:
        payload = request.json or {}
    except Exception:
        payload = {}
    try:
        if fn == "competitions":
            return j(kb.competitions_list(
                payload.get("group", "general"), payload.get("category", "all"),
                payload.get("sort_by", "latestDeadline"), int(payload.get("page", 1)),
                payload.get("search", "")))
        if fn == "detail":
            return j(kb.competition_pages(payload["ref"]))
        if fn == "files":
            return j(kb.competition_files(payload["ref"]))
        if fn == "leaderboard":
            return j(kb.competition_leaderboard(payload["ref"]))
        if fn == "submissions":
            return j(kb.competition_submissions(payload["ref"]))
        if fn == "topics":
            return j(kb.competition_topics(payload["ref"]))
        if fn == "kernels":
            return j(kb.kernels_list(payload["ref"], int(payload.get("page", 1)),
                                     payload.get("sort_by", "voteCount"), payload.get("search", "")))
        if fn == "kernel_pull":
            return j(kb.kernel_pull(payload["ref"]))
        if fn == "download_data":
            return j(kb.competition_download_start(payload["ref"], payload.get("dest_dir")))
        if fn == "download_status":
            return j(kb.download_status(payload["ref"]))
        if fn == "submit":
            return j(kb.competition_submit(payload["ref"], payload["file_path"], payload.get("message", "")))
        if fn == "submit_limits":
            return j(kb.submission_limits(payload["ref"]))
        if fn == "entered_deadlines":
            return j(kb.entered_deadlines())
        if fn == "pick_file":
            return j(pick_file_dialog())
        if fn == "trans_batch":
            texts = payload.get("texts", [])
            hit = kb.trans_get_batch(texts)
            todo = [t for t in texts if t not in hit]
            if todo:
                fresh = translator.translate_batch(todo)
                if fresh:
                    hit.update(fresh)
                    kb.trans_set_batch(fresh)
            return j(hit)
        if fn == "trans_doc":
            ref, page_name = payload["ref"], payload["page_name"]
            cache_key = f"transdoc_{ref}_{page_name}"
            cached = kb.cache_get(cache_key, max_age=3600 * 24 * 7)
            if cached is not None:
                return j({"cached": True, "text": cached})
            pages = kb.competition_pages(ref)
            aliases = {
                "overview": ["Description", "overview", "Overview"],
                "evaluation": ["Evaluation", "evaluation"],
                "data": ["data-description", "Data", "data"],
                "rules": ["rules", "Rules"],
                "faq": ["Frequently Asked Questions", "faq", "FAQ"],
            }
            src = None
            for n in aliases.get(page_name, [page_name]):
                src = next((p["content"] for p in pages["pages"] if p["name"] == n), None)
                if src is not None:
                    break
            if src is None:
                return j({"error": "该比赛没有此页面: " + page_name})
            text = translator.translate_long(src)
            kb.cache_set(cache_key, text)
            return j({"cached": False, "text": text})
        if fn == "llm_status":
            return j(translator.llm_status())
        if fn == "save_llm_config":
            path = ROOT / "app" / "llm_config.json"
            path.write_text(json.dumps({
                "base_url": payload.get("base_url", ""),
                "api_key": payload.get("api_key", ""),
                "model": payload.get("model", "gpt-4o-mini"),
            }, ensure_ascii=False), encoding="utf-8")
            return j({"ok": True})
        return j({"error": "unknown api: " + fn})
    except Exception as e:
        kb.log(f"api {fn} error: {e}")
        return j({"error": str(e)})


# ---------------- Win32 原生文件选择对话框 ----------------

def pick_file_dialog():
    """调用 Windows 原生「打开文件」对话框，返回绝对路径。
    浏览器 input[type=file] 拿不到真实路径（File.path 已不可用），故走 Win32。"""
    try:
        import win32gui
    except ImportError:
        # 没有 pywin32 时用 comdlg 兜底
        try:
            buf = ctypes.create_unicode_buffer(260)
            buf.value = "\0" * 260
            OFN = "\x00" * 0  # 占位
            # GetOpenFileNameA/W 结构体较长，直接用 pywin32 不可时的简易方案：
            import subprocess
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Add-Type -AssemblyName System.Windows.Forms;"
                 "$f=New-Object System.Windows.Forms.OpenFileDialog;"
                 "$f.Filter='提交文件 (*.csv;*.zip)|*.csv;*.zip|所有文件 (*.*)|*.*';"
                 "[void]$f.ShowDialog();$f.FileName"],
                capture_output=True, text=True, timeout=300, creationflags=0x08000000)
            fp = (r.stdout or "").strip()
            return {"path": fp if fp and os.path.exists(fp) else ""}
        except Exception as e:
            kb.log(f"pick_file fallback error: {e}")
            return {"path": "", "error": str(e)}
    try:
        import win32con

        def _proc(hwnd, msg, wparam, lparam):
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        # 简洁方案：用 GetOpenFileNameW via ctypes 直接构造 OPENFILENAMEW
        # 这里用更稳的 pywin32 ChooseFile 封装不可用，改为 ctypes
        raise NotImplementedError
    except Exception:
        pass
    # ctypes 实现 OPENFILENAMEW
    try:
        hwnd = 0
        OFN_ALLOWMULTISELECT = 0x200
        buf = ctypes.create_unicode_buffer(1024 * 32)
        class OPENFILENAMEW(ctypes.Structure):
            _fields_ = [("lStructSize", ctypes.c_uint32), ("hwndOwner", ctypes.c_void_p),
                        ("hInstance", ctypes.c_void_p), ("lpstrFilter", ctypes.c_wchar_p),
                        ("lpstrCustomFilter", ctypes.c_wchar_p), ("nMaxCustomFilter", ctypes.c_uint32),
                        ("nFilterIndex", ctypes.c_uint32), ("lpstrFile", ctypes.c_wchar_p),
                        ("nMaxFile", ctypes.c_uint32), ("lpstrFileTitle", ctypes.c_wchar_p),
                        ("nMaxFileTitle", ctypes.c_uint32), ("lpstrInitialDir", ctypes.c_wchar_p),
                        ("lpstrTitle", ctypes.c_wchar_p), ("Flags", ctypes.c_uint32),
                        ("nFileOffset", ctypes.c_uint16), ("nFileExtension", ctypes.c_uint16),
                        ("lpstrDefExt", ctypes.c_wchar_p), ("lCustData", ctypes.c_void_p),
                        ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", ctypes.c_wchar_p),
                        ("pvReserved", ctypes.c_void_p), ("dwReserved", ctypes.c_uint32),
                        ("FlagsEx", ctypes.c_uint32)]
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = hwnd
        ofn.lpstrFilter = "提交文件 (*.csv;*.zip)\0*.csv;*.zip\0所有文件 (*.*)\0*.*\0"
        ofn.lpstrFile = ctypes.cast(buf, ctypes.c_wchar_p)
        ofn.nMaxFile = len(buf)
        ofn.Flags = 0x00080000 | 0x00000004  # OFN_EXPLORER | OFN_HIDEREADONLY
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
        if ok:
            return {"path": buf.value}
        return {"path": ""}
    except Exception as e:
        kb.log(f"pick_file ctypes error: {e}")
        return {"path": "", "error": str(e)}


def open_app_window(url):
    """优先 Edge app 模式，失败则浏览器打开"""
    import subprocess
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application\msedgewebview2.exe",
    ]
    for exe in candidates:
        if os.path.exists(exe):
            try:
                subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={ROOT / '_profile'}",
                                  "--window-size=1280,840"])
                return
            except Exception:
                continue
    webbrowser.open(url)


def check_single_instance():
    """单实例：如果已有实例占用端口，直接把窗口拉起来然后退出本进程"""
    try:
        ur.urlopen(f"http://127.0.0.1:{PORT}/index.html", timeout=1.5)
        kb.log("already running, just reopen window")
        print("检测到应用已在运行，直接唤起窗口。")
        open_app_window(f"http://127.0.0.1:{PORT}/index.html")
        sys.exit(0)
    except Exception:
        pass


def start_server_thread():
    """直接用标准库 ThreadingWSGIServer 起 bottle app：多线程，
    防止文件对话框等阻塞请求卡死整个服务"""
    from wsgiref.simple_server import WSGIServer, WSGIRequestHandler
    from socketserver import ThreadingMixIn
    import bottle

    class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
        daemon_threads = True
        allow_reuse_address = True

    class QuietHandler(WSGIRequestHandler):
        def log_message(self, fmt, *args):
            pass  # 静默访问日志，避免刷屏

    httpd = ThreadingWSGIServer(("127.0.0.1", PORT), QuietHandler)
    httpd.set_app(app)
    httpd.serve_forever()


def main():
    check_single_instance()
    t = threading.Thread(target=start_server_thread, daemon=True)
    t.start()
    # 等 server 就绪
    for _ in range(30):
        try:
            ur.urlopen(f"http://127.0.0.1:{PORT}/index.html", timeout=2)
            break
        except Exception:
            time.sleep(0.5)
    print(f"服务就绪: http://127.0.0.1:{PORT}")
    open_app_window(f"http://127.0.0.1:{PORT}/index.html")
    print("窗口已打开，Ctrl+C 退出（关闭此进程即退出应用）")
    reminder.start_background()  # 截止提醒后台线程
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("bye")


if __name__ == "__main__":
    main()
