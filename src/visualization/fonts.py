"""Discover and validate Korean TrueType fonts for static RPL figures."""

from __future__ import annotations

import os
import re
from hashlib import sha256
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.ttLib import TTFont, TTLibError
from matplotlib import font_manager, get_cachedir
from matplotlib.ft2font import FT2Font

KOREAN_CSS_FONT_STACK = (
    '"Noto Sans KR", "Noto Sans CJK KR", "Nanum Gothic", "Malgun Gothic", '
    '"Apple SD Gothic Neo", sans-serif'
)
_FAMILY_ORDER = ("notosanskr", "notosanscjkkr", "nanumgothic", "malgungothic")
_NAME_TOKENS = (*_FAMILY_ORDER, "malgun", "나눔고딕", "맑은고딕")
_PROBE = "재활용 폐기물 제주시 수원시 가나다 한글 각"


class KoreanFontError(RuntimeError):
    """A verified Korean TrueType font is required for publication exports."""


@dataclass(frozen=True)
class KoreanFont:
    family: str
    path: Path
    source_path: Path

def _normalized(name: str) -> str:
    return re.sub(r"[\W_]", "", name.casefold())


def _candidate_paths() -> list[Path]:
    user_fonts = [
        Path.home() / ".local/share/fonts",
        Path.home() / ".fonts",
        Path.home() / "Library/Fonts",
    ]
    if local_app_data := os.environ.get("LOCALAPPDATA"):
        user_fonts.append(Path(local_app_data) / "Microsoft/Windows/Fonts")
    if windows := os.environ.get("WINDIR"):
        user_fonts.append(Path(windows) / "Fonts")
    registered = {Path(entry.fname) for entry in font_manager.fontManager.ttflist}
    registered.update(map(Path, font_manager.findSystemFonts()))
    registered.update(map(Path, font_manager.findSystemFonts(list(map(str, user_fonts)))))
    return sorted(
        (
            path for path in registered
            if any(token in _normalized(path.stem) for token in _NAME_TOKENS)
        ),
        key=lambda path: (len(path.stem), str(path).casefold()),
    )


@lru_cache(maxsize=32)
def _font_glyphs(path: Path) -> frozenset[int]:
    return frozenset(FT2Font(str(path)).get_charmap())


def _regular_truetype(path: Path) -> Path | None:
    """Accept regular TrueType outlines or instantiate a variable font at regular weight."""
    with TTFont(path, fontNumber=0, lazy=True) as font:
        # Noto is also distributed with CFF outlines, which do not meet the PDF contract.
        if "glyf" not in font or "loca" not in font:
            return None
        if "fvar" not in font:
            return path if font["OS/2"].usWeightClass == 400 else None
        location = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
        if "wght" in location:
            location["wght"] = 400
        fingerprint = sha256(path.read_bytes()).hexdigest()[:16]
        cache = Path(get_cachedir()) / "rpl-fonts"
        cache.mkdir(parents=True, exist_ok=True)
        output = cache / f"{path.stem}-regular-{fingerprint}.ttf"
        if not output.is_file():
            # A fixed instance preserves the intended weight in all three renderers.
            with TemporaryDirectory(dir=cache) as temporary:
                result = instantiateVariableFont(font, location, inplace=True, updateFontNames=True)
                target = Path(temporary) / output.name
                result.save(target)
                target.replace(output)
        return output


@lru_cache(maxsize=4)
def _discover(override: str | None) -> KoreanFont:
    candidates = [Path(override).expanduser()] if override else _candidate_paths()
    matches = []
    for path in candidates:
        try:
            family = FT2Font(str(path)).family_name
            normalized = _normalized(family)
            priority = next(
                (i for i, name in enumerate(_FAMILY_ORDER) if normalized.startswith(name)),
                len(_FAMILY_ORDER),
            )
            if priority == len(_FAMILY_ORDER):
                continue
            regular = _regular_truetype(path)
            if regular is not None and {ord(c) for c in _PROBE} <= _font_glyphs(regular):
                family = FT2Font(str(regular)).family_name
                matches.append((priority, KoreanFont(family, regular.resolve(), path.resolve())))
        except (OSError, RuntimeError, TTLibError, ValueError, KeyError):
            continue
    if not matches:
        value = f" 지정된 RPL_KOREAN_FONT 경로는 {override}입니다." if override else ""
        raise KoreanFontError(
            "한글 글리프를 지원하는 TrueType 글꼴을 찾을 수 없습니다. "
            "Noto Sans KR의 TTF 배포본, 나눔고딕 또는 맑은 고딕을 설치하거나 "
            f"RPL_KOREAN_FONT에 사용 가능한 TTF 경로를 지정해 주세요.{value}"
        )
    chosen = min(matches, key=lambda match: match[0])[1]
    if not any(Path(entry.fname).resolve() == chosen.path for entry in font_manager.fontManager.ttflist):
        font_manager.fontManager.addfont(chosen.path)
    return chosen


def korean_font() -> KoreanFont:
    """Use the first installed, verified candidate in the publication font order."""
    return _discover(os.environ.get("RPL_KOREAN_FONT"))


def _is_hangul(codepoint: int) -> bool:
    return any(
        start <= codepoint <= end
        for start, end in (
            (0x1100, 0x11FF), (0x3130, 0x318F), (0xA960, 0xA97F),
            (0xAC00, 0xD7AF), (0xD7B0, 0xD7FF), (0xFFA0, 0xFFDC),
        )
    )


def validate_korean_text(texts: list[str], font: KoreanFont) -> None:
    """Reject missing Hangul early. Rendering also checks non-Hangul glyphs."""
    supported = _font_glyphs(font.path)
    missing = sorted({c for text in texts for c in text if _is_hangul(ord(c)) and ord(c) not in supported})
    if missing:
        detail = ", ".join(f"{c} (U+{ord(c):04X})" for c in missing)
        raise KoreanFontError(f"{font.family} 글꼴에 필요한 한글 글리프가 없습니다. {detail}")
