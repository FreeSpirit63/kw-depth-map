# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
"""Image API choices and standard image-output estimates, checked 2026-12-07.

Sources: ai.google.dev/gemini-api/docs/pricing and the output-token calculator at
developers.openai.com/api/docs/guides/image-generation#calculating-costs.
"""
import math


OPENAI_MODELS = ("gpt-image-2.6-sunburst", "gpt-image-2.6-flare",
                 "gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-2")
GEMINI_MODELS = {
    "gemini-nano-banana-2.1": ("Nano Banana 2.1 · balanced", {"1K": .0336, "2K": .0504, "4K": .113}),
    "gemini-3.1-flash-lite-image": ("Nano Banana 2 Lite · fast drafts", {"1K": .0336}),
    "gemini-3-pro-image": ("Nano Banana Pro · premium detail", {"1K": .134, "2K": .134, "4K": .24}),
    "gemini-3.1-flash-image": ("Nano Banana 2 · earlier Flash", {"512": .045, "1K": .067, "2K": .101, "4K": .151}),
    "gemini-2.5-flash-image": ("Nano Banana · legacy", {"1K": .039}),
}


def native_openai_size(size):
    width, height = size
    if width == height:
        return 1024, 1024
    return (1536, 1024) if width > height else (1024, 1536)


def output_estimate(model, setting, size):
    if model in GEMINI_MODELS:
        return GEMINI_MODELS[model][1][setting.upper()]
    grid = {"low": 16, "medium": 48, "high": 96} if model == "gpt-image-2" else {
        "low": 16, "medium": 24, "high": 48, "xhigh": 64, "max": 96,
    }
    longer, shorter = sorted(native_openai_size(size), reverse=True)
    divisions = grid[setting.lower()]
    tokens = math.ceil(divisions * round(divisions * shorter / longer)
                       * (2_000_000 + longer * shorter) / 4_000_000)
    if model.startswith("gpt-image-2.6"):
        tokens = math.ceil(tokens * {"low": 4.2, "medium": 3.3}.get(setting.lower(), 1))
    return tokens * 30 / 1_000_000


def model_tip(model):
    if model in GEMINI_MODELS:
        return GEMINI_MODELS[model][0]
    if model.endswith("sunburst"):
        return "Sunburst · for precise layouts and detailed finished artwork"
    if model.endswith("flare"):
        return "Flare · for fast drafts and style exploration"
    return "GPT Image 2 · earlier general-purpose image model"
