"""Configuration read from environment variables (or a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_MODEL = "openrouter/free"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


class MissingKeyError(RuntimeError):
    """Raised when a required API key is not configured."""


def _float(name: str, default: float) -> float:
    value = os.getenv(name)
    return float(value) if value else default


@dataclass(frozen=True)
class Settings:
    openrouter_api_key: str = ""
    serper_api_key: str = ""
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    temperature: float = 0.3
    # USD per million tokens, used only for the cost estimate. Free models cost 0.
    price_input_per_m: float = 0.0
    price_output_per_m: float = 0.0

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        load_dotenv()
        values = {
            "openrouter_api_key": os.getenv("OPENROUTER_API_KEY", ""),
            "serper_api_key": os.getenv("SERPER_API_KEY", ""),
            "model": os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL,
            "base_url": os.getenv("OPENROUTER_BASE_URL") or DEFAULT_BASE_URL,
            "temperature": _float("LLM_TEMPERATURE", 0.3),
            "price_input_per_m": _float("PRICE_INPUT_PER_M", 0.0),
            "price_output_per_m": _float("PRICE_OUTPUT_PER_M", 0.0),
        }
        values.update({k: v for k, v in overrides.items() if v not in (None, "")})
        return cls(**values)  # type: ignore[arg-type]

    def require_keys(self) -> None:
        missing = [
            name
            for name, value in (
                ("OPENROUTER_API_KEY", self.openrouter_api_key),
                ("SERPER_API_KEY", self.serper_api_key),
            )
            if not value
        ]
        if missing:
            raise MissingKeyError(
                f"Missing {', '.join(missing)}. Copy .env.example to .env and fill it in."
            )

    def estimate_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return round(
            prompt_tokens / 1e6 * self.price_input_per_m
            + completion_tokens / 1e6 * self.price_output_per_m,
            6,
        )
