# -*- coding: utf-8 -*-
"""翻译层：LLM 优先（OpenAI 兼容接口），备选免translate库；术语表统一译法。
不引入密钥时自动降级为仅术语表替换 + 缓存，应用仍可用。"""
import json
import os
import re
import time
import urllib.request

GLOSSARY = {
    "leaderboard": "排行榜", "submission": "提交", "submissions": "提交记录",
    "competition": "比赛", "competitions": "比赛", "notebook": "Notebook",
    "notebooks": "Notebook", "kernel": "Kernel", "dataset": "数据集",
    "evaluation": "评估方式", "metric": "评估指标", "deadline": "截止时间",
    "team": "队伍", "teams": "队伍数", "prize": "奖金", "reward": "奖励",
    "featured": "精选赛", "research": "科研赛", "playground": "练习赛",
    "getting started": "入门赛", "recruitment": "招聘赛", "masters": "大师赛",
    "cross validation": "交叉验证", "ensemble": "集成学习", "baseline": "基线",
    "public score": "公开榜得分", "private score": "私有榜得分",
    "code competition": "代码赛", "cpu": "CPU", "gpu": "GPU", "tpu": "TPU",
}

SYS_PROMPT = (
    "你是 Kaggle 数据科学平台的中文本地化译者。把英文文本准确翻译成简体中文。"
    "要求：保留 Markdown 格式、代码块、专有名词（Python库名、函数名、模型名如 XGBoost/LSTM）、"
    "URL 和 HTML 标签不翻译；术语统一：leaderboard=排行榜, submission=提交, ensemble=集成学习, "
    "baseline=基线, feature=特征, cross validation=交叉验证。只输出译文，不加任何解释。"
)


def _llm_config():
    """从环境变量或缓存配置读取 LLM 设置；无则返回 None"""
    cfg_path = os.path.join(os.path.dirname(__file__), "llm_config.json")
    cfg = {}
    if os.path.exists(cfg_path):
        try:
            cfg = json.loads(open(cfg_path, encoding="utf-8").read())
        except Exception:
            cfg = {}
    base = cfg.get("base_url") or os.environ.get("LLM_BASE_URL") or ""
    key = cfg.get("api_key") or os.environ.get("LLM_API_KEY") or ""
    model = cfg.get("model") or os.environ.get("LLM_MODEL") or "gpt-4o-mini"
    if base and key:
        return {"base_url": base.rstrip("/"), "api_key": key, "model": model}
    return None


def _llm_translate(texts):
    cfg = _llm_config()
    if not cfg:
        return None
    # 合并成编号列表一次请求，省 token
    numbered = "\n".join(f"[{i}] {t}" for i, t in enumerate(texts))
    body = json.dumps({
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": SYS_PROMPT},
            {"role": "user", "content": "翻译以下编号条目，输出同样编号格式的译文：\n" + numbered},
        ],
        "temperature": 0.1,
    }).encode("utf-8")
    req = urllib.request.Request(
        cfg["base_url"] + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + cfg["api_key"]},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        out = {}
        for line in content.split("\n"):
            m = re.match(r"\s*\[(\d+)\]\s*(.+)", line)
            if m:
                idx = int(m.group(1))
                if 0 <= idx < len(texts):
                    out[texts[idx]] = m.group(2).strip()
        # 补漏行的
        if len(out) < len(texts):
            rest = re.split(r"\[\d+\]", content)
            for i, seg in enumerate(rest):
                seg = seg.strip()
                if i < len(texts) and seg and texts[i] not in out:
                    out[texts[i]] = seg
        return out
    except Exception as e:
        print("LLM translate failed:", e)
        return None


def _fallback_translate(text):
    """无 LLM 时的降级：术语表替换 + 原文保留（跳过 URL/链接/代码，避免破坏结构）"""
    # 先保护 URL、markdown 链接、行内代码
    tokens = []

    def _protect(m):
        tokens.append(m.group(0))
        return f"\x00{len(tokens)-1}\x00"

    text = re.sub(r"(https?://\S+|\[[^\]]*\]\([^)]*\)|`[^`]+`)", _protect, text)
    out = text
    for en, zh in GLOSSARY.items():
        out = re.sub(rf"\b{re.escape(en)}\b", f"{zh}({en})" if len(en) > 4 else zh, out, flags=re.I)
    # 还原
    def _restore(m):
        return tokens[int(m.group(1))]
    out = re.sub(r"\x00(\d+)\x00", _restore, out)
    return out


def translate_batch(texts):
    """入口： texts 去重后的待翻列表。返回 {原文: 译文}"""
    texts = [t for t in texts if t and t.strip()]
    if not texts:
        return {}
    result = _llm_translate(texts)
    if result is None:
        result = {t: _fallback_translate(t) for t in texts}
    return result


def translate_long(doc):
    """长文档翻译：按 Markdown 段落切块，跳过代码块/表格行，逐块翻译后拼接。
    doc: str。返回 中文全文 str。"""
    cfg = _llm_config()
    if not cfg:
        return _fallback_translate(doc)
    lines = doc.split("\n")
    out_lines = []
    in_code = False
    buf = []

    def flush():
        if not buf:
            return
        chunk = "\n".join(buf)
        if len(chunk) < 4 or not re.search(r"[A-Za-z]{3}", chunk):
            out_lines.append(chunk)
        else:
            r = _llm_translate([chunk])
            out_lines.append(r.get(chunk, chunk) if r else chunk)
        buf.clear()

    for line in lines:
        s = line.strip()
        if s.startswith("```"):
            flush()
            in_code = not in_code
            out_lines.append(line)
            continue
        if in_code:
            out_lines.append(line)
            continue
        # 表格行 / 纯链接 / 图片行不翻
        if s.startswith("|") or re.match(r"^(!?\[.*\]\(.*\)|https?://\S+)$", s):
            flush()
            out_lines.append(line)
            continue
        buf.append(line)
        # 每 30 行冲一次，控制单次请求体积
        if sum(len(x) for x in buf) > 3500:
            flush()
    flush()
    return "\n".join(out_lines)


def llm_status():
    return {"configured": _llm_config() is not None}
