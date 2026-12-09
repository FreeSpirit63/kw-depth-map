# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
"""Local image-generation cost history, in USD at standard API rates (2026-12-07)."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import sqlite3


# USD per million tokens: text input, image output, text/thinking output.
# These requests are text-to-image, with no uploaded images or external tools.
GEMINI_RATES = {
    "gemini-nano-banana-2.1": (1.5, 30, 7.5),
    "gemini-3.1-flash-lite-image": (.25, 30, 1.5),
    "gemini-3-pro-image": (2, 120, 12),
    "gemini-3.1-flash-image": (.5, 60, 3),
    "gemini-2.5-flash-image": (.3, 30, 0),
}
NANO_USD = 1_000_000_000


def token_count(value):
    return value if type(value) is int and value >= 0 else None


def modality_counts(items, field):
    counts = {}
    for item in items if isinstance(items, list) else ():
        if isinstance(item, dict):
            count = token_count(item.get(field))
            modality = str(item.get("modality", "")).lower()
            if count is not None:
                counts[modality] = counts.get(modality, 0) + count
    return counts


@dataclass(frozen=True)
class ImageCost:
    nanodollars: int | None
    basis: str


def image_cost(provider, model, payload, has_image, estimate):
    """Prefer returned metering. An unknown outcome is never a zero-dollar charge."""
    legacy = model == "gemini-2.5-flash-image"
    usage = payload.get("usageMetadata" if legacy else "usage")
    usage = usage if isinstance(usage, dict) else {}
    extra_cost = 0
    if provider == "OpenAI":
        inputs = token_count(usage.get("input_tokens"))
        details = usage.get("output_tokens_details") or {}
        images = token_count(details.get("image_tokens")) if isinstance(details, dict) else None
        if images is None:
            images = token_count(usage.get("output_tokens"))
        input_rate, image_rate = 5, 30
    else:
        input_rate, image_rate, text_rate = GEMINI_RATES[model]
        inputs = token_count(usage.get("promptTokenCount" if legacy else "total_input_tokens"))
        counts = modality_counts(
            usage.get("candidatesTokensDetails" if legacy else "output_tokens_by_modality"),
            "tokenCount" if legacy else "tokens",
        )
        images = counts.get("image")
        thoughts = token_count(usage.get("thoughtsTokenCount" if legacy else "total_thought_tokens"))
        extra_cost = ((thoughts or 0) + counts.get("text", 0)) * text_rate / 1_000_000
    # Providers occasionally omit the modality breakdown. Never count all
    # Gemini output as image tokens when it may include text or thoughts.
    if images is not None and (images > 0 or not has_image):
        amount = images * image_rate / 1_000_000
        basis = "Reported usage" if inputs is not None else "Reported output only"
    elif has_image:
        amount = estimate
        basis = "Estimated image output"
    elif inputs is not None or extra_cost:
        amount = 0
        basis = "Partial usage"
    else:
        return ImageCost(None, "Unconfirmed")
    amount += (inputs or 0) * input_rate / 1_000_000 + extra_cost
    return ImageCost(round(amount * NANO_USD), basis)


class SpendingLedger:
    def __init__(self, path=None):
        self.path = path or (Path(os.environ.get("LOCALAPPDATA", Path.home())) /
                             "DepthMapStudio" / "image-spending.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS generations (
                    batch TEXT NOT NULL, item INTEGER NOT NULL, started TEXT NOT NULL,
                    provider TEXT NOT NULL, model TEXT NOT NULL, setting TEXT NOT NULL,
                    amount INTEGER, basis TEXT NOT NULL, PRIMARY KEY (batch, item)
                )
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def begin(self, batch, item, provider, model, setting):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO generations VALUES (?, ?, ?, ?, ?, ?, NULL, 'Unconfirmed')",
                       (batch, item, datetime.now().astimezone().isoformat(timespec="seconds"),
                        provider, model, setting))

    def finish(self, batch, item, cost):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE generations SET amount=?, basis=? WHERE batch=? AND item=?",
                       (cost.nanodollars, cost.basis, batch, item))

    def totals(self, batch):
        month = datetime.now().strftime("%Y-%m")
        with closing(self.connect()) as db:
            return db.execute("""
                SELECT COALESCE(SUM(CASE WHEN batch=? THEN amount ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN substr(started,1,7)=? THEN amount ELSE 0 END), 0),
                       COALESCE(SUM(amount),0), COUNT(*) - COUNT(amount)
                FROM generations
            """, (batch, month)).fetchone()

    def recent(self):
        with closing(self.connect()) as db:
            return db.execute("""
                SELECT started,provider,model,setting,item,amount,basis FROM generations
                ORDER BY rowid DESC LIMIT 200
            """).fetchall()


def dollars(nanodollars):
    return "Unknown" if nanodollars is None else f"${nanodollars / NANO_USD:,.4f}"
