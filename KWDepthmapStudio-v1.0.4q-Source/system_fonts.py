# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

from PIL import ImageFont


@dataclass(frozen=True)
class FontFace:
    family: str
    style: str
    path: Path
    index: int
    variation: bytes | None = None

    @property
    def weight(self):
        style = self.style.lower().replace(" ", "").replace("-", "")
        for label, weight in (
            ("ultralight", 200), ("extralight", 200), ("thin", 100), ("light", 300),
            ("semibold", 600), ("demibold", 600), ("extrabold", 800), ("ultrabold", 800),
            ("black", 900), ("heavy", 900), ("bold", 700), ("medium", 500),
        ):
            if label in style:
                return weight
        return 400

    @property
    def slant(self):
        style = self.style.lower()
        if "italic" in style:
            return "italic"
        return "oblique" if "oblique" in style else "normal"

    def load(self, size):
        font = ImageFont.truetype(str(self.path), size, index=self.index)
        if self.variation is not None:
            font.set_variation_by_name(self.variation)
        return font


def font_paths():
    windows = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    personal = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Microsoft" / "Windows" / "Fonts"
    for directory in (personal, windows):
        if directory.is_dir():
            yield from directory.iterdir()
    if os.name != "nt":
        return
    import winreg

    for hive, directory in ((winreg.HKEY_CURRENT_USER, personal), (winreg.HKEY_LOCAL_MACHINE, windows)):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    _, value, kind = winreg.EnumValue(key, index)
                    if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                        path = Path(os.path.expandvars(value))
                        yield path if path.is_absolute() else directory / path
        except OSError:
            continue


@lru_cache(maxsize=1)
def installed_fonts():
    fonts = {}
    seen = set()
    for path in font_paths():
        if path.suffix.lower() not in (".ttf", ".otf", ".ttc", ".otc") or path in seen:
            continue
        seen.add(path)
        count = 1
        if path.suffix.lower() in (".ttc", ".otc"):
            try:
                with path.open("rb") as file:
                    header = file.read(12)
                if len(header) == 12 and header[:4] == b"ttcf":
                    count = min(1000, int.from_bytes(header[8:12], "big"))
            except OSError:
                continue
        for index in range(count):
            try:
                font = ImageFont.truetype(str(path), 12, index=index)
                family, style = font.getname()
            except OSError:
                continue
            label = family if style.lower() in ("regular", "normal", "roman", "book") else f"{family} — {style}"
            fonts.setdefault(label, FontFace(family, style, path, index))
            try:
                variants = font.get_variation_names()
            except OSError:
                continue
            for variant in variants:
                style_name = variant.decode("utf-8", errors="replace")
                label = f"{family} — {style_name}"
                fonts.setdefault(label, FontFace(family, style_name, path, index, variant))
    return dict(sorted(fonts.items(), key=lambda item: item[0].casefold()))


def refresh_installed_fonts():
    installed_fonts.cache_clear()
    return installed_fonts()
