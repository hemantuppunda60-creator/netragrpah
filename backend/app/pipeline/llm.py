"""OpenAI-compatible optional LLM client with pseudonymisation (spec §12.5)."""

from __future__ import annotations

import ipaddress
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.settings_store import get_setting

logger = structlog.get_logger(__name__)

_PHONE_RE = re.compile(r"\+?\d[\d\s\-]{8,14}\d")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PLATE_RE = re.compile(r"\b[A-Z]{2}\d{1,2}[A-Z]{1,4}\d{3,4}\b")
_ACCT_RE = re.compile(r"\b(?:[A-Z]{2,8}\d{3,}|\d{9,18})\b")


def is_local_llm_host(base_url: str) -> bool:
    """Return True if base_url targets localhost, a Docker service name, or a private IP."""
    if not base_url:
        return True
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1"} or "." not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def pseudonymise_facts(
    facts: list[dict[str, Any]],
    *,
    person_names: list[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Replace sensitive tokens with reversible placeholders before sending to LLM (§12.5)."""
    mapping: dict[str, str] = {}
    rev: dict[str, str] = {}
    counters = {"PERSON": 0, "PHONE": 0, "ACCOUNT": 0, "VEHICLE": 0, "EMAIL": 0}

    def _sub(kind: str, val: str) -> str:
        if val in rev:
            return rev[val]
        counters[kind] += 1
        token = f"[{kind}_{counters[kind]}]"
        mapping[token] = val
        rev[val] = token
        return token

    names_sorted = sorted(
        {n for n in (person_names or []) if n and len(n) >= 3}, key=len, reverse=True
    )

    def _mask_str(s: str) -> str:
        for name in names_sorted:
            if name in s:
                s = s.replace(name, _sub("PERSON", name))
        s = _EMAIL_RE.sub(lambda m: _sub("EMAIL", m.group(0)), s)
        s = _PHONE_RE.sub(lambda m: _sub("PHONE", m.group(0)), s)
        s = _PLATE_RE.sub(lambda m: _sub("VEHICLE", m.group(0)), s)
        s = _ACCT_RE.sub(lambda m: _sub("ACCOUNT", m.group(0)), s)
        return s

    masked_facts: list[dict[str, Any]] = []
    for f in facts:
        item = {k: v for k, v in f.items() if k not in {"address_text", "notes"}}
        if "text" in item and isinstance(item["text"], str):
            item["text"] = _mask_str(item["text"])
        if "quote" in item and isinstance(item["quote"], str):
            item["quote"] = _mask_str(item["quote"])
        masked_facts.append(item)
    return masked_facts, mapping


def depseudonymise_text(text: str, mapping: dict[str, str]) -> str:
    """Restore pseudonymised placeholders in the LLM output."""
    out = text
    for token, original in mapping.items():
        out = out.replace(token, original)
    return out


def complete(
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    max_tokens: int | None = None,
    temperature: float | None = None,
    db: Session | None = None,
) -> str:
    """Call the configured OpenAI-compatible /chat/completions endpoint (§12.5)."""
    settings = get_settings()
    if not settings.LLM_BASE_URL:
        raise RuntimeError("LLM_BASE_URL is not configured.")
    if db is not None and not bool(get_setting("llm.enabled", False, db=db)):
        raise RuntimeError("llm.enabled is false.")

    model = (
        (get_setting("llm.model", "", db=db) if db is not None else "")
        or settings.LLM_MODEL
        or "default"
    )
    temp = float(
        temperature
        if temperature is not None
        else (get_setting("llm.temperature", 0.2, db=db) if db is not None else 0.2)
    )
    toks = int(
        max_tokens
        if max_tokens is not None
        else (get_setting("llm.max_tokens", 800, db=db) if db is not None else 800)
    )

    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if settings.LLM_API_KEY:
        headers["Authorization"] = f"Bearer {settings.LLM_API_KEY}"

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temp,
        "max_tokens": toks,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_exc: Exception | None = None
    for attempt in range(2):
        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            usage = data.get("usage") or {}
            logger.info(
                "llm_completion",
                model=model,
                duration_ms=elapsed_ms,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                attempt=attempt + 1,
            )
            return str(data["choices"][0]["message"]["content"])
        except Exception as exc:
            last_exc = exc
            logger.warning("llm_completion_failed", attempt=attempt + 1, error=str(exc))
    assert last_exc is not None
    raise last_exc
