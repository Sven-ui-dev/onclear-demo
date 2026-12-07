"""Konfiguration aus Umgebungsvariablen und optionaler .env-Datei."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> None:
    """Liest KEY=VALUE-Zeilen aus .env, ohne bestehende Variablen zu überschreiben."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    test_mode: bool = False
    anthropic_key: str = ""
    redteam_provider: str = "anthropic"  # anthropic | mistral | openai
    mistral_key: str = ""
    openai_key: str = ""
    model_extraktor: str = "claude-sonnet-5-5"
    model_gutachter: str = "claude-sonnet-5-5"
    model_fast: str = "claude-haiku-5-5"
    model_redteam: str = "claude-sonnet-5-5"
    max_calls: int = 40
    max_cost_eur: float = 5.0
    usd_eur: float = 0.92
    # Preise je 1 Mio. Token in USD: (Eingabe, Ausgabe). Aus der Preisliste des Anbieters eintragen.
    prices: dict = field(default_factory=dict)
    katalog_dir: Path = ROOT / "katalog"
    normtexte_dir: Path = ROOT / "normtexte"
    prompts_dir: Path = ROOT / "prompts"
    runs_dir: Path = ROOT / "runs"
    workers: int = 4

    @classmethod
    def from_env(cls, test_mode: bool = False) -> "Settings":
        load_dotenv()
        env = os.environ
        s = cls(
            test_mode=test_mode or env.get("ONCLEAR_TEST", "") in ("1", "true", "ja"),
            anthropic_key=env.get("ANTHROPIC_API_KEY", ""),
            redteam_provider=env.get("REDTEAM_PROVIDER", "anthropic").lower(),
            mistral_key=env.get("MISTRAL_API_KEY", ""),
            openai_key=env.get("OPENAI_API_KEY", ""),
            model_extraktor=env.get("MODEL_EXTRAKTOR", cls.model_extraktor),
            model_gutachter=env.get("MODEL_GUTACHTER", cls.model_gutachter),
            model_fast=env.get("MODEL_FAST", cls.model_fast),
            model_redteam=env.get("MODEL_REDTEAM", cls.model_redteam),
            max_calls=int(_f("MAX_CALLS", 40)),
            max_cost_eur=_f("MAX_COST_EUR", 5.0),
            usd_eur=_f("USD_EUR", 0.92),
            workers=int(_f("WORKERS", 4)),
        )
        if env.get("ONCLEAR_RUNS_DIR"):
            s.runs_dir = Path(env["ONCLEAR_RUNS_DIR"])
        s.prices = {
            # Annahmen, bitte mit der aktuellen Preisliste ersetzen (USD je 1 Mio. Token).
            "default": (_f("PRICE_IN_DEFAULT", 3.0), _f("PRICE_OUT_DEFAULT", 15.0)),
            s.model_fast: (_f("PRICE_IN_FAST", 1.0), _f("PRICE_OUT_FAST", 5.0)),
            "mock": (0.0, 0.0),
        }
        return s

    def price(self, model: str) -> tuple[float, float]:
        return self.prices.get(model, self.prices["default"])

    def check_live(self) -> list[str]:
        """Gibt fehlende Einstellungen für den Live-Modus zurück."""
        missing = []
        if not self.anthropic_key:
            missing.append("ANTHROPIC_API_KEY")
        if self.redteam_provider == "mistral" and not self.mistral_key:
            missing.append("MISTRAL_API_KEY (REDTEAM_PROVIDER=mistral)")
        if self.redteam_provider == "openai" and not self.openai_key:
            missing.append("OPENAI_API_KEY (REDTEAM_PROVIDER=openai)")
        return missing
