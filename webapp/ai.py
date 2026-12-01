"""Bring-your-own-key AI analysis.

Providers:
  anthropic  - Claude via the official `anthropic` SDK (pip install anthropic)
  openai     - OpenAI Chat Completions
  gemini     - Google Gemini generateContent
  compatible - any OpenAI-compatible endpoint (Ollama, DeepSeek, OpenRouter, LM Studio, ...)

Keys are supplied by the user and stored only in the local data/settings.json.
"""
from __future__ import annotations

import json
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT_FILE = os.path.join(ROOT, "SPX-VIX-Bottom-Detection-Prompt.md")

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-5",
    "gemini": "gemini-2.5-pro",
    "compatible": "",
}


def system_prompt() -> str:
    with open(PROMPT_FILE, encoding="utf-8") as f:
        spec = f.read()
    return (spec + "\n\n---\nYou are running inside a local dashboard. A deterministic rule engine has already "
            "fetched Yahoo Finance data and computed the snapshot below. Use ONLY the numbers in the snapshot; "
            "if something is missing, say so. Do not fabricate prices or economic-calendar events. "
            "You may disagree with the engine's Level if the evidence warrants, but explain why.")


def _tidy(v):
    """Round floats so the model quotes 7182.78 / -13.36%, not 7182.7798 / -13.3616146808%."""
    if isinstance(v, float):
        return round(v, 2 if abs(v) >= 10 else 4)
    if isinstance(v, dict):
        return {k: _tidy(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_tidy(x) for x in v]
    return v


def user_prompt(snapshot: dict, events: list, language: str) -> str:
    slim = _tidy({k: v for k, v in snapshot.items() if k not in ("sources", "chart")})
    for k in ("term_structure", "spx"):
        if isinstance(slim.get(k), dict):
            slim[k] = {kk: vv for kk, vv in slim[k].items() if kk != "history"}
    lang = "Simplified Chinese (简体中文)" if language == "zh" else "English"
    return ("Rule-engine snapshot (JSON):\n```json\n" + json.dumps(slim, ensure_ascii=False, indent=1) + "\n```\n\n"
            "Recent events (newest last):\n```json\n" + json.dumps(events[-10:], ensure_ascii=False, indent=1) + "\n```\n\n"
            f"Write the alert in the Mandatory Alert Output Format (section 9), in {lang}, using Markdown. "
            "Start with Market Classification and Action Assessment.")


def _post_json(url: str, body: dict, headers: dict, timeout: int = 180) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None


def _anthropic(cfg: dict, system: str, user: str) -> str:
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("Claude 需要 anthropic SDK：pip install anthropic（install.sh 会自动安装）") from None
    client = anthropic.Anthropic(api_key=cfg["api_key"], timeout=180.0)
    try:
        msg = client.beta.messages.create(
            model=cfg.get("model") or DEFAULT_MODELS["anthropic"],
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise RuntimeError("Claude API key 无效 / invalid API key") from None
    except anthropic.RateLimitError:
        raise RuntimeError("Claude 速率限制，请稍后重试 / rate limited") from None
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error {e.status_code}: {e.message}") from None
    except anthropic.APIConnectionError:
        raise RuntimeError("无法连接 Claude API / connection error") from None
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request (refusal).")
    return "".join(b.text for b in msg.content if b.type == "text")


def _openai_like(base: str, cfg: dict, system: str, user: str) -> str:
    headers = {"Authorization": f"Bearer {cfg['api_key']}"} if cfg.get("api_key") else {}
    model = cfg.get("model") or DEFAULT_MODELS.get(cfg["provider"], "")
    if not model:
        raise RuntimeError("请在设置里填写模型名称 / model name required")
    out = _post_json(base.rstrip("/") + "/chat/completions", {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }, headers)
    return out["choices"][0]["message"]["content"]


def _gemini(cfg: dict, system: str, user: str) -> str:
    model = cfg.get("model") or DEFAULT_MODELS["gemini"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.request.quote(model)}:generateContent"
    out = _post_json(url, {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
    }, {"x-goog-api-key": cfg["api_key"]})
    cands = out.get("candidates") or []
    if not cands:
        raise RuntimeError("Gemini returned no candidates: " + json.dumps(out.get("promptFeedback", {}))[:300])
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))


def analyze(cfg: dict, snapshot: dict, events: list) -> str:
    provider = cfg.get("provider") or ""
    if provider != "compatible" and not cfg.get("api_key"):
        raise RuntimeError("请先在设置中填写 API Key / set an API key in Settings first")
    system, user = system_prompt(), user_prompt(snapshot, events, cfg.get("language", "zh"))
    if provider == "anthropic":
        return _anthropic(cfg, system, user)
    if provider == "openai":
        return _openai_like("https://api.openai.com/v1", cfg, system, user)
    if provider == "gemini":
        return _gemini(cfg, system, user)
    if provider == "compatible":
        if not cfg.get("base_url"):
            raise RuntimeError("请填写 Base URL，例如 http://localhost:11434/v1 / base URL required")
        return _openai_like(cfg["base_url"], cfg, system, user)
    raise RuntimeError("未选择 AI 提供商 / no provider selected")
