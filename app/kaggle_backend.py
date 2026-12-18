# -*- coding: utf-8 -*-
"""Kaggle 数据层：官方 API 封装，供桌面应用调用
v2: 统一 API 重试 / Notebook 代码入口 / 异步下载任务 / 截止提醒数据"""
import json
import os
import time
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path

CACHE_DIR = Path(os.environ.get("KAGGLE_BUDDY_CACHE", Path.home() / ".kaggle_buddy"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = CACHE_DIR / "app.log"
_lock = threading.Lock()
_downloads = {}  # ref -> {"status": "running|done|error", "path": str, "pct": int, "msg": str}


def log(msg):
    """写日志（供排障）"""
    try:
        with _lock:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now().strftime('%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _api():
    from kaggle.api.kaggle_api_extended import KaggleApi
    api = KaggleApi()
    api.authenticate()
    return api


def _retry(fn, tries=3, delay=2, what=""):
    """API 网络请求统一重试"""
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:
            last = e
            if i < tries - 1:
                log(f"retry {i+1}/{tries} {what}: {e}")
                time.sleep(delay * (i + 1))
    raise last


def _cache_path(key):
    safe = key.replace("/", "_")
    return CACHE_DIR / f"{safe}.json"


def cache_get(key, max_age):
    """带过期时间的缓存读取；max_age 秒。失败返回 None。"""
    p = _cache_path(key)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if max_age > 0 and time.time() - data.get("_ts", 0) > max_age:
            return None
        return data.get("data")
    except Exception:
        return None


def cache_set(key, data):
    with _lock:
        p = _cache_path(key)
        p.write_text(json.dumps({"_ts": time.time(), "data": data}, ensure_ascii=False), encoding="utf-8")


def _comp_dict(c):
    """统一比赛对象结构"""
    ref = (c.ref or "").rstrip("/").split("/")[-1] if c.ref else ""
    dl = getattr(c, "deadline", None)
    return {
        "ref": ref,
        "title": c.title or "",
        "subtitle": getattr(c, "subtitle", "") or "",
        "description": c.description or "",
        "category": c.category or "",
        "reward": c.reward or "",
        "deadline": str(dl) if dl else "",
        "deadlineTs": dl.timestamp() if isinstance(dl, datetime) else 0,
        "teamCount": c.team_count or 0,
        "userHasEntered": bool(c.user_has_entered),
        "userRank": getattr(c, "user_rank", 0) or 0,
        "isKernelsOnly": bool(c.is_kernels_submissions_only),
        "evaluationMetric": getattr(c, "evaluation_metric", "") or "",
        "maxDailySubmissions": getattr(c, "max_daily_submissions", 0) or 0,
        "enabledDate": str(getattr(c, "enabled_date", "") or ""),
        "thumbnail": getattr(c, "thumbnail_image_url", "") or "",
    }


# ---------------- 比赛 ----------------

def competitions_list(group="general", category="all", sort_by="latestDeadline", page=1, search=""):
    key = f"comps_{group}_{category}_{sort_by}_{page}_{search}"
    cached = cache_get(key, max_age=600)  # 10 分钟缓存
    if cached is not None:
        return {"cached": True, "items": cached}
    api = _api()
    kwargs = dict(group=group, category=category, sort_by=sort_by, page=page)
    if search:
        kwargs["search"] = search
    resp = _retry(lambda: api.competitions_list(**kwargs), what=f"comps {group} p{page}")
    comps = getattr(resp, "competitions", None) or (resp if isinstance(resp, list) else [])
    items = [_comp_dict(c) for c in comps]
    cache_set(key, items)
    return {"cached": False, "items": items}


def competition_pages(ref):
    """比赛页面正文（Overview/Evaluation/Data/Rules 等），Markdown 或 HTML"""
    key = f"pages_{ref}"
    cached = cache_get(key, max_age=3600 * 24)  # 正文 24h 缓存
    if cached is not None:
        return {"cached": True, "pages": cached}
    api = _api()
    pages = _retry(lambda: api.competition_list_pages(ref) or [], what=f"pages {ref}")
    out = [{"name": p.name, "content": p.content or "", "mime": p.mime_type or ""} for p in pages]
    cache_set(key, out)
    return {"cached": False, "pages": out}


def competition_files(ref):
    key = f"files_{ref}"
    cached = cache_get(key, max_age=3600 * 6)
    if cached is not None:
        return {"cached": True, "files": cached}
    api = _api()
    resp = _retry(lambda: api.competition_list_files(ref), what=f"files {ref}")
    files = getattr(resp, "files", None) or (resp if isinstance(resp, list) else [])
    out = [{"name": f.name or "", "size": getattr(f, "total_bytes", 0) or 0} for f in files]
    cache_set(key, out)
    return {"cached": False, "files": out}


def competition_leaderboard(ref, top=50):
    key = f"lb_{ref}_{top}"
    cached = cache_get(key, max_age=600)
    if cached is not None:
        return {"cached": True, "rows": cached}
    api = _api()
    lb = _retry(lambda: api.competition_leaderboard_view(ref) or [], what=f"lb {ref}")
    rows = [
        {"rank": getattr(e, "rank", i + 1) or i + 1, "team": e.team_name or "", "score": str(e.score or "")}
        for i, e in enumerate(lb[:top])
    ]
    cache_set(key, rows)
    return {"cached": False, "rows": rows}


def competition_submissions(ref):
    key = f"subs_{ref}"
    cached = cache_get(key, max_age=120)
    if cached is not None:
        return {"cached": True, "subs": cached}
    api = _api()
    subs = _retry(lambda: api.competition_submissions(ref) or [], what=f"subs {ref}")
    out = [
        {
            "date": str(getattr(s, "date", "") or ""),
            "description": getattr(s, "description", "") or "",
            "status": str(getattr(s, "status", "") or ""),
            "publicScore": str(getattr(s, "public_score", "") or ""),
            "privateScore": str(getattr(s, "private_score", "") or ""),
            "fileName": getattr(s, "file_name", "") or "",
        }
        for s in subs
    ]
    cache_set(key, out)
    return {"cached": False, "subs": out}


def competition_topics(ref):
    key = f"topics_{ref}"
    cached = cache_get(key, max_age=600)
    if cached is not None:
        return {"cached": True, "topics": cached}
    api = _api()
    resp = _retry(lambda: api.competition_list_topics(ref), what=f"topics {ref}")
    topics = getattr(resp, "topics", None) or []
    out = [
        {
            "id": str(t.id or ""),
            "title": t.title or "",
            "author": t.author_name or "",
            "comments": t.comment_count or "0",
            "votes": t.votes or 0,
            "lastActive": str(t.last_comment_post_date or ""),
            "url": t.topic_url or "",
        }
        for t in topics
    ]
    cache_set(key, out)
    return {"cached": False, "topics": out}


# ---------------- Notebook 代码 ----------------

def kernels_list(competition, page=1, sort_by="voteCount", search=""):
    """列出比赛关联的公开 Notebook"""
    key = f"kernels_{competition}_{page}_{sort_by}_{search}"
    cached = cache_get(key, max_age=3600)
    if cached is not None:
        return {"cached": True, "items": cached}
    api = _api()
    kwargs = dict(competition=competition, page=page, page_size=20, sort_by=sort_by)
    if search:
        kwargs["search"] = search
    resp = _retry(lambda: api.kernels_list(**kwargs), what=f"kernels {competition}")
    items_raw = resp if isinstance(resp, list) else getattr(resp, "kernels", None) or []
    items = []
    for k in items_raw:
        author = getattr(k, "author", None)
        items.append({
            "ref": getattr(k, "ref", "") or "",
            "title": getattr(k, "title", "") or "",
            "author": (getattr(author, "name", "") or getattr(author, "displayName", "") or "") if author else "",
            "votes": getattr(k, "total_votes", 0) or 0,
            "language": getattr(k, "language", "") or "",
            "kernelType": getattr(k, "kernel_type", "") or "",
        })
    cache_set(key, items)
    return {"cached": False, "items": items}


def kernel_pull(ref):
    """拉取 Notebook 代码正文。返回 {code: str, isNotebook: bool}"""
    key = f"kernelpull_{ref}"
    cached = cache_get(key, max_age=3600 * 24 * 3)
    if cached is not None:
        return cached
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="kb_kernel_")
    api = _api()
    _retry(lambda: api.kernels_pull(ref, tmp, quiet=True), what=f"kernel_pull {ref}")
    files = os.listdir(tmp)
    code, is_nb = "", False
    for f in files:
        if f.endswith((".ipynb", ".py", ".r", ".md", ".txt")):
            p = os.path.join(tmp, f)
            content = open(p, encoding="utf-8", errors="replace").read()
            if f.endswith(".ipynb"):
                is_nb = True
                # ipynb -> 提取 code cell 源码，拼成可读文本
                code = _ipynb_to_text(content, f)
            else:
                code = content
            break
    shutil.rmtree(tmp, ignore_errors=True)
    out = {"code": code, "isNotebook": is_nb, "file": files[0] if files else ""}
    cache_set(key, out)
    return out


def _ipynb_to_text(raw, fname):
    """把 .ipynb JSON 转成带 cell 标记的可读文本（代码+输出摘要）"""
    try:
        nb = json.loads(raw)
        parts = [f"# 📓 {fname}"]
        for i, cell in enumerate(nb.get("cells", []), 1):
            ctype = cell.get("cell_type", "code")
            src = cell.get("source", "")
            src = "".join(src) if isinstance(src, list) else str(src)
            if ctype == "markdown":
                parts.append(f"\n---\n**[Cell {i} · Markdown]**\n{src}")
            elif ctype == "code":
                parts.append(f"\n---\n**[Cell {i} · Code]**\n```python\n{src}\n```")
                # 输出摘要（截断）
                outs = cell.get("outputs", [])
                snippets = []
                for o in outs[:3]:
                    t = o.get("text", "")
                    t = "".join(t) if isinstance(t, list) else str(t)
                    if t and t.strip():
                        snippets.append(t.strip()[:400])
                if snippets:
                    parts.append(f"**[输出]**\n```\n{chr(10).join(snippets)[:1200]}\n```")
        return "\n".join(parts)
    except Exception:
        return raw


# ---------------- 提交 ----------------

def competition_submit(ref, file_path, message):
    api = _api()
    _retry(lambda: api.competition_submit(file_path, message, ref), what=f"submit {ref}")
    return {"ok": True}


def submission_limits(ref):
    api = _api()
    lim = _retry(lambda: api.competition_get_submission_limits(ref), what=f"limits {ref}")
    return {
        "today": getattr(lim, "num_today", 0) or 0,
        "total": getattr(lim, "num_total", 0) or 0,
        "allowance": getattr(lim, "num_allowed_now", 0) or 0,
    }


# ---------------- 数据下载（异步任务 + 进度） ----------------

def competition_download_start(ref, dest_dir=None):
    """启动后台下载任务，立即返回任务状态"""
    st = _downloads.get(ref)
    if st and st["status"] == "running":
        return {"ok": True, "status": "running", "msg": "已有下载任务进行中"}
    dest = Path(dest_dir) if dest_dir else Path.home() / "kaggle-data" / ref
    _downloads[ref] = {"status": "running", "path": str(dest), "pct": 0, "msg": "准备下载…"}

    def _worker():
        try:
            api = _api()
            dest.mkdir(parents=True, exist_ok=True)
            _downloads[ref]["msg"] = "下载中（大文件需要几分钟）…"
            api.competition_download_files(ref, path=str(dest), quiet=True)
            _downloads[ref].update({"status": "done", "pct": 100, "msg": "下载完成"})
            log(f"download done: {ref} -> {dest}")
        except Exception as e:
            _downloads[ref].update({"status": "error", "msg": str(e)})
            log(f"download error: {ref}: {e}\n{traceback.format_exc()}")

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "status": "running"}


def download_status(ref):
    st = _downloads.get(ref)
    if not st:
        return {"status": "none"}
    return st


# ---------------- 截止提醒数据 ----------------

def entered_deadlines():
    """已参赛比赛的截止信息（供提醒），带 1 小时缓存"""
    key = "entered_dl_1h"
    cached = cache_get(key, max_age=3600)
    if cached is not None:
        return {"items": cached}
    api = _api()
    resp = _retry(lambda: api.competitions_list(group="entered", page=1), what="entered comps")
    comps = getattr(resp, "competitions", None) or []
    now = time.time()
    items = []
    for c in comps:
        dl = getattr(c, "deadline", None)
        if not isinstance(dl, datetime):
            continue
        dts = dl.timestamp()
        if dts > now:  # 只留未截止的
            items.append({
                "ref": (c.ref or "").rstrip("/").split("/")[-1],
                "title": c.title or "",
                "deadline": str(dl),
                "deadlineTs": dts,
                "userRank": getattr(c, "user_rank", 0) or 0,
            })
    items.sort(key=lambda x: x["deadlineTs"])
    cache_set(key, items)
    return {"items": items}


# ---------------- 翻译缓存 ----------------

TRANS_CACHE = CACHE_DIR / "translations.json"


def _load_trans():
    if TRANS_CACHE.exists():
        try:
            return json.loads(TRANS_CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def trans_get_batch(texts):
    """批量查翻译缓存，返回 {原文: 译文}，只含已翻译的"""
    store = _load_trans()
    return {t: store[t] for t in texts if t in store}


def trans_set_batch(pairs):
    """批量写入翻译缓存 {原文: 译文}"""
    with _lock:
        store = _load_trans()
        store.update(pairs)
        # 控制体积：超过 8 万条时丢弃最旧的一半（dict 保序）
        if len(store) > 80000:
            items = list(store.items())[40000:]
            store = dict(items)
        TRANS_CACHE.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}
