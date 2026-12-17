# -*- coding: utf-8 -*-
"""Kaggle 数据层：官方 API 封装，供桌面应用调用"""
import json
import os
import time
import threading
from pathlib import Path

CACHE_DIR = Path(os.environ.get("KAGGLE_BUDDY_CACHE", Path.home() / ".kaggle_buddy"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()


def _api():
    from kaggle.api.kaggle_api_extended import KaggleApi
    api = KaggleApi()
    api.authenticate()
    return api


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
    return {
        "ref": ref,
        "title": c.title or "",
        "subtitle": getattr(c, "subtitle", "") or "",
        "description": c.description or "",
        "category": c.category or "",
        "reward": c.reward or "",
        "deadline": str(c.deadline) if c.deadline else "",
        "deadlineRaw": getattr(c, "deadline", None).__str__() or "",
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
    resp = api.competitions_list(**kwargs)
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
    pages = api.competition_list_pages(ref) or []
    out = [{"name": p.name, "content": p.content or "", "mime": p.mime_type or ""} for p in pages]
    cache_set(key, out)
    return {"cached": False, "pages": out}


def competition_files(ref):
    key = f"files_{ref}"
    cached = cache_get(key, max_age=3600 * 6)
    if cached is not None:
        return {"cached": True, "files": cached}
    api = _api()
    resp = api.competition_list_files(ref)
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
    lb = api.competition_leaderboard_view(ref) or []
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
    subs = api.competition_submissions(ref) or []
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
    resp = api.competition_list_topics(ref)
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


# ---------------- 提交 ----------------

def competition_submit(ref, file_path, message):
    api = _api()
    api.competition_submit(file_path, message, ref)
    return {"ok": True}


def competition_submit_wait(ref, file_path, message, timeout=1800):
    """提交并等待打分完成，返回最终 publicScore"""
    api = _api()
    api.competition_submit(file_path, message, ref)
    # 轮询最新一条提交状态
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(20)
        subs = api.competition_submissions(ref) or []
        if subs:
            latest = subs[0]
            status = getattr(latest, "status", "")
            if status == "COMPLETE":
                return {"ok": True, "status": status, "publicScore": str(getattr(latest, "public_score", "") or "")}
            if status in ("REJECTED", "FAILED"):
                return {"ok": False, "status": status, "error": getattr(latest, "error_description", "") or ""}
    return {"ok": False, "status": "PENDING", "error": "等待评分超时，请稍后在提交记录中查看"}


def submission_limits(ref):
    api = _api()
    lim = api.competition_get_submission_limits(ref)
    return {
        "today": getattr(lim, "num_today", 0) or 0,
        "total": getattr(lim, "num_total", 0) or 0,
        "allowance": getattr(lim, "num_allowed_now", 0) or 0,
    }


# ---------------- 数据下载 ----------------

def competition_download(ref, dest_dir=None):
    """下载比赛数据到指定目录（默认 工作区/kaggle-data/<ref>）"""
    api = _api()
    dest = Path(dest_dir) if dest_dir else Path.home() / "kaggle-data" / ref
    dest.mkdir(parents=True, exist_ok=True)
    api.competition_download_files(ref, path=str(dest), quiet=True)
    return {"ok": True, "path": str(dest)}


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
