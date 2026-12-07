"""Modellanbieter: Anthropic (Rollen), OpenAI-kompatibel (z. B. Mistral fürs Red-Team), Mock (Testmodus).

Alle Aufrufe laufen über ``Ledger``: Er zählt Aufrufe und Kosten und bricht bei Überschreitung ab.
Netzwerkzugriffe nutzen nur die Standardbibliothek.
"""
from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from .schema import SchemaError, validate


class BudgetExceeded(RuntimeError):
    """Abbruchgrenze (Aufrufe oder Kosten) erreicht."""


class ProviderError(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0


@dataclass
class CallRecord:
    rolle: str
    anbieter: str
    modell: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    kosten_eur: float
    dauer_ms: int


@dataclass
class Ledger:
    max_calls: int
    max_cost_eur: float
    price_fn: Callable[[str], tuple[float, float]]
    usd_eur: float = 0.92
    records: list[CallRecord] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def calls(self) -> int:
        return len(self.records)

    @property
    def cost_eur(self) -> float:
        return round(sum(r.kosten_eur for r in self.records), 4)

    def reserve(self) -> None:
        with self._lock:
            if self.calls >= self.max_calls:
                raise BudgetExceeded(f"Höchstzahl von {self.max_calls} Modellaufrufen erreicht")
            if self.cost_eur >= self.max_cost_eur:
                raise BudgetExceeded(f"Kostengrenze von {self.max_cost_eur:.2f} € erreicht")

    def add(self, rolle: str, anbieter: str, modell: str, prompt_version: str, usage: Usage, dauer_ms: int) -> CallRecord:
        p_in, p_out = self.price_fn(modell)
        usd = (usage.input_tokens * p_in + usage.output_tokens * p_out) / 1_000_000
        rec = CallRecord(rolle, anbieter, modell, prompt_version, usage.input_tokens,
                         usage.output_tokens, round(usd * self.usd_eur, 5), dauer_ms)
        with self._lock:
            self.records.append(rec)
        return rec


# ---- Eingabeblöcke ---------------------------------------------------------------
# Rollen bauen ihre Nachricht aus Blöcken:
#   {"type": "text", "text": "..."}
#   {"type": "image", "media_type": "image/png", "data": <bytes>}
#   {"type": "pdf", "data": <bytes>}


def _post_json(url: str, headers: dict, payload: dict, timeout: int = 120, retries: int = 4) -> dict:
    body = json.dumps(payload).encode("utf-8")
    delay = 2.0
    last: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body, headers={**headers, "content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:500]
            last = ProviderError(f"HTTP {e.code}: {text}")
            if e.code in (408, 409, 429, 500, 502, 503, 504, 529) and attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise last from None
        except (urllib.error.URLError, TimeoutError) as e:
            last = ProviderError(f"Netzwerkfehler: {e}")
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise last from None
    raise last or ProviderError("unbekannter Fehler")


MAX_TOKENS_OBERGRENZE = 16000


def mit_standardwerten(data, schema: dict):
    """Ergänzt fehlende Felder der obersten Ebene, für die das Schema einen Standardwert festlegt
    (z. B. leere Liste bei 'auffaelligkeiten'). Andere Lücken bleiben Fehler."""
    if isinstance(data, dict):
        for key, sub in schema.get("properties", {}).items():
            if key not in data and "default" in sub:
                data[key] = json.loads(json.dumps(sub["default"]))
    return data


class Provider:
    name = "base"
    letzter_stop: str | None = None

    def __init__(self, ledger: Ledger):
        self.ledger = ledger
        self.hook = None  # Callback(rolle, modell, prompt_version, system, blocks, data, record)

    def call(self, rolle: str, prompt_version: str, system: str, blocks: list[dict],
             schema: dict, model: str, max_tokens: int = 4000) -> dict:
        """Führt einen Aufruf aus, prüft das Schema und wiederholt einmal bei ungültiger Ausgabe."""
        last_err: Exception | None = None
        hint: str | None = None
        for attempt in range(2):
            self.ledger.reserve()
            t0 = time.time()
            self.letzter_stop = None
            data, usage = self._raw(rolle, system, blocks, schema, model, max_tokens, hint=hint)
            rec = self.ledger.add(rolle, self.name, model, prompt_version, usage, int((time.time() - t0) * 1000))
            abgeschnitten = self.letzter_stop in ("max_tokens", "length")
            data = mit_standardwerten(data, schema)
            try:
                validate(data, schema)
                if abgeschnitten:
                    # formal gültig, aber mitten im Text abgebrochen: nicht verwenden
                    raise SchemaError("$: Antwort wurde an der Längengrenze abgeschnitten")
                if self.hook:
                    self.hook(rolle, model, prompt_version, system, blocks, data, rec)
                return data
            except SchemaError as e:
                last_err = e
                if abgeschnitten:
                    max_tokens = min(max_tokens * 2, MAX_TOKENS_OBERGRENZE)
                    hint = ("Die letzte Antwort war zu lang und wurde abgeschnitten. Antworte knapper: "
                            "kurze Formulierungen, keine Wiederholungen, nur prüfrelevante Inhalte.")
                else:
                    hint = f"Die letzte Antwort war ungültig ({e}). Antworte exakt nach Schema."
        raise ProviderError(f"Ungültige Ausgabe der Rolle {rolle}: {last_err}")

    def _raw(self, rolle, system, blocks, schema, model, max_tokens, hint=None) -> tuple[dict, Usage]:
        raise NotImplementedError


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, ledger: Ledger, api_key: str):
        super().__init__(ledger)
        self.api_key = api_key
        self.base = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
        # Anpassungen an Modelle, die bestimmte Parameter ablehnen (werden beim ersten 400er gelernt)
        self.erzwingen = True      # tool_choice {"type": "tool"}
        self.temperatur = True     # temperature: 0

    def _content(self, blocks: list[dict]) -> list[dict]:
        out = []
        for b in blocks:
            if b["type"] == "text":
                out.append({"type": "text", "text": b["text"]})
            elif b["type"] == "image":
                out.append({"type": "image", "source": {"type": "base64", "media_type": b["media_type"],
                                                        "data": base64.b64encode(b["data"]).decode()}})
            elif b["type"] == "pdf":
                out.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                           "data": base64.b64encode(b["data"]).decode()}})
        return out

    def _payload(self, rolle, system, content, schema, model, max_tokens) -> dict:
        sys_text = system
        if not self.erzwingen:
            sys_text += ("\n\nAntworte ausschließlich, indem du das Werkzeug 'antwort' genau einmal aufrufst. "
                         "Schreibe keinen freien Text.")
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "system": [{"type": "text", "text": sys_text, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "tools": [{"name": "antwort", "description": f"Strukturierte Antwort der Rolle {rolle}",
                       "input_schema": schema}],
            "tool_choice": {"type": "tool", "name": "antwort"} if self.erzwingen else {"type": "auto"},
        }
        if self.temperatur:
            payload["temperature"] = 0
        return payload

    def _raw(self, rolle, system, blocks, schema, model, max_tokens, hint=None):
        content = self._content(blocks)
        if hint:
            content.append({"type": "text", "text": hint})
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        resp = None
        for _ in range(3):
            try:
                resp = _post_json(f"{self.base}/v1/messages", headers,
                                  self._payload(rolle, system, content, schema, model, max_tokens))
                break
            except ProviderError as e:
                text = str(e)
                if "HTTP 400" in text and "tool_choice" in text and self.erzwingen:
                    self.erzwingen = False      # Modell erlaubt kein erzwungenes Werkzeug -> auto
                    continue
                if "HTTP 400" in text and "temperature" in text and self.temperatur:
                    self.temperatur = False     # Modell erlaubt keine feste Temperatur
                    continue
                raise
        self.letzter_stop = resp.get("stop_reason")
        data = None
        texte = []
        for block in resp.get("content", []):
            if block.get("type") == "tool_use":
                data = block.get("input")
                break
            if block.get("type") == "text":
                texte.append(block.get("text", ""))
        if data is None:
            # Ausweg: JSON aus dem Freitext lesen (ohne erzwungenes Werkzeug möglich)
            roh = "\n".join(texte)
            start, ende = roh.find("{"), roh.rfind("}")
            if start >= 0 and ende > start:
                try:
                    data = json.loads(roh[start:ende + 1])
                except json.JSONDecodeError:
                    data = None
        if data is None:
            raise ProviderError(f"Keine strukturierte Antwort von {model}: {str(resp)[:300]}")
        u = resp.get("usage", {})
        usage = Usage(u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                      u.get("output_tokens", 0), u.get("cache_read_input_tokens", 0))
        # Cache-Lesezugriffe sind günstiger; vereinfachend mit 10 % des Eingabepreises angesetzt.
        usage.input_tokens += int(usage.cache_read_tokens * 0.1)
        return data, usage


class OpenAICompatProvider(Provider):
    """Chat-Completions-API (Mistral, OpenAI und kompatible). JSON-Modus, Schema im Prompt."""

    def __init__(self, ledger: Ledger, api_key: str, base_url: str, name: str):
        super().__init__(ledger)
        self.api_key = api_key
        self.base = base_url.rstrip("/")
        self.name = name

    def _raw(self, rolle, system, blocks, schema, model, max_tokens, hint=None):
        parts = []
        for b in blocks:
            if b["type"] == "text":
                parts.append({"type": "text", "text": b["text"]})
            elif b["type"] == "image":
                uri = f"data:{b['media_type']};base64,{base64.b64encode(b['data']).decode()}"
                parts.append({"type": "image_url", "image_url": {"url": uri}})
        sys_text = (system + "\n\nAntworte ausschließlich mit einem JSON-Objekt nach diesem JSON-Schema:\n"
                    + json.dumps(schema, ensure_ascii=False))
        if hint:
            parts.append({"type": "text", "text": hint})
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": sys_text}, {"role": "user", "content": parts}],
        }
        resp = _post_json(f"{self.base}/chat/completions", {"authorization": f"Bearer {self.api_key}"}, payload)
        try:
            self.letzter_stop = resp["choices"][0].get("finish_reason")
            text = resp["choices"][0]["message"]["content"]
            data = json.loads(text)
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise ProviderError(f"Antwort von {model} nicht lesbar: {e}") from None
        u = resp.get("usage", {})
        return data, Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


def build_providers(settings, ledger: Ledger) -> dict[str, tuple[Provider, str]]:
    """Ordnet jeder Rolle (Anbieter, Modell) zu."""
    if settings.test_mode:
        from .mock import MockProvider
        mock = MockProvider(ledger)
        return {r: (mock, "mock") for r in ("extraktor", "rechercheur", "gutachter", "redteam")}

    main = AnthropicProvider(ledger, settings.anthropic_key)
    if settings.redteam_provider == "mistral":
        red = OpenAICompatProvider(ledger, settings.mistral_key,
                                   os.environ.get("MISTRAL_BASE_URL", "https://api.mistral.ai/v1"), "mistral")
    elif settings.redteam_provider == "openai":
        red = OpenAICompatProvider(ledger, settings.openai_key,
                                   os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), "openai")
    else:
        red = main
    return {
        "extraktor": (main, settings.model_extraktor),
        "rechercheur": (main, settings.model_fast),
        "gutachter": (main, settings.model_gutachter),
        "redteam": (red, settings.model_redteam),
    }
