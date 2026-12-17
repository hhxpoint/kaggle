# -*- coding: utf-8 -*-
"""Kaggle 中文伴侣：内置 HTTP 服务 + Edge App 模式窗口
(pywebview+WebView2 在部分环境初始化后不导航，故改用 Edge --app 稳妥方案)"""
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))

import kaggle_backend as kb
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
        if fn == "download_data":
            return j(kb.competition_download(payload["ref"]))
        if fn == "submit":
            return j(kb.competition_submit(payload["ref"], payload["file_path"], payload.get("message", "")))
        if fn == "submit_limits":
            return j(kb.submission_limits(payload["ref"]))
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
        return j({"error": str(e)})


def open_app_window(url):
    """优先 Edge app 模式，失败则浏览器打开"""
    import subprocess
    candidates = [
        r"C://Program Files (x86)//Microsoft//Edge//Application//msedge.exe",
        r"C://Program Files//Microsoft//Edge//Application//msedge.exe",
        r"C://Program Files (x86)//Microsoft//EdgeWebView//Application//msedgewebview2.exe",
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


def main():
    t = threading.Thread(target=lambda: app.run(host="127.0.0.1", port=PORT, quiet=False), daemon=True)
    t.start()
    # 等 server 就绪
    import urllib.request as ur
    for _ in range(30):
        try:
            ur.urlopen(f"http://127.0.0.1:{PORT}/index.html", timeout=2)
            break
        except Exception:
            time.sleep(0.5)
    print(f"服务就绪: http://127.0.0.1:{PORT}")
    open_app_window(f"http://127.0.0.1:{PORT}/index.html")
    print("窗口已打开，Ctrl+C 退出（关闭此进程即退出应用）")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("bye")


if __name__ == "__main__":
    main()
