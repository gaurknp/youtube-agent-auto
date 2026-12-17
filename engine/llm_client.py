"""Pluggable LLM client (Gemini, OpenAI, Anthropic, Ollama) with zero-key fallback."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests

CONFIG_PATH = Path(__file__).resolve().parent.parent / "data" / "settings.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "provider": "offline",  # offline | gemini | openai | anthropic | ollama
    "api_key": "",
    "model": "",
    "ollama_url": "http://localhost:11434",
    "watcher_enabled": False,
    "watcher_interval_sec": 10,
    "niche_channels": [
        "UCq-Fj5jknLsUf-MWSy4_brA",
        "UCFFbwnve3yF62-tVXkTyHqg",
        "UCSJ4gkVC6NrvII8umztf0Ow",
    ],
}


def load_settings() -> dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            merged.update(data)
        except Exception:
            pass
    # Auto-detect env API keys if still in default offline mode
    if merged.get("provider") == "offline" and not merged.get("api_key"):
        if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
            merged["provider"] = "gemini"
            merged["api_key"] = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY", "")
        elif os.environ.get("OPENAI_API_KEY"):
            merged["provider"] = "openai"
            merged["api_key"] = os.environ.get("OPENAI_API_KEY", "")
        elif os.environ.get("ANTHROPIC_API_KEY"):
            merged["provider"] = "anthropic"
            merged["api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    return merged


def save_settings(new_settings: dict[str, Any]) -> dict[str, Any]:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    current = load_settings()
    current.update(new_settings)
    CONFIG_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current


def is_ai_configured(settings: dict[str, Any] | None = None) -> bool:
    s = settings or load_settings()
    prov = s.get("provider", "offline")
    if prov == "offline":
        return False
    if prov == "ollama":
        return bool(s.get("model"))
    return bool(s.get("api_key"))


def generate_text(
    system_prompt: str,
    user_prompt: str,
    settings: dict[str, Any] | None = None,
    temperature: float = 0.7,
) -> str | None:
    """Call the configured LLM provider, or return None if offline/unconfigured."""
    s = settings or load_settings()
    prov = s.get("provider", "offline")
    api_key = (s.get("api_key") or "").strip()
    model = (s.get("model") or "").strip()

    if prov == "offline" or (prov != "ollama" and not api_key):
        return None

    try:
        if prov == "gemini":
            m = model or "gemini-4-hydrogen"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"temperature": temperature},
            }
            resp = requests.post(url, json=payload, timeout=45)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]

        if prov == "openai":
            m = model or "gpt-4o-mini"
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": m,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=45,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

        if prov == "anthropic":
            m = model or "claude-3-5-sonnet-latest"
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": m,
                    "max_tokens": 2048,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
                timeout=45,
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]

        if prov == "ollama":
            m = model or "llama3.1"
            base = (s.get("ollama_url") or "http://localhost:11434").rstrip("/")
            resp = requests.post(
                f"{base}/api/chat",
                json={
                    "model": m,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json()["message"]["content"]
    except Exception as exc:
        return f"[AI_ERROR] {exc}"

    return None
