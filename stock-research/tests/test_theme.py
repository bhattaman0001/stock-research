"""The app's theme: a subtle, minimal light and dark look, with readable contrast."""
import tomllib
from pathlib import Path

CONFIG = Path(__file__).parents[1] / ".streamlit" / "config.toml"


def _lum(hex_colour: str) -> float:
    c = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted([_lum(a), _lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def theme() -> dict:
    return tomllib.loads(CONFIG.read_text())["theme"]


def test_both_light_and_dark_are_set():
    t = theme()
    assert "light" in t and "dark" in t and t["font"].startswith("'Inter'")


def test_the_accent_is_slate_blue_and_white_button_text_stays_readable():
    t = theme()
    assert t["light"]["primaryColor"].upper() == "#334E68"
    for mode in ("light", "dark"):
        assert contrast(t[mode]["primaryColor"], "#FFFFFF") >= 4.5


def test_body_text_has_strong_contrast_in_both_modes():
    t = theme()
    for mode in ("light", "dark"):
        assert contrast(t[mode]["textColor"], t[mode]["backgroundColor"]) >= 7


def test_sidebars_have_a_full_colour_set():
    t = theme()
    for mode in ("light", "dark"):
        side = t[mode]["sidebar"]
        assert {"backgroundColor", "secondaryBackgroundColor", "textColor", "borderColor", "primaryColor", "linkColor"} <= set(side)
