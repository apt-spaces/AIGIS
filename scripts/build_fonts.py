"""Build the static Plus Jakarta Sans instances bundled in aigis/fonts/.

Source: the variable font PlusJakartaSans[wght].ttf (SIL Open Font License 1.1).
Each instance is pinned to one weight (200 to 800) and has the font's own
tabular-figures lookups (tnum) merged into the always-on 'ccmp' feature, so
Qt5 and Qt6 render aligned digits without needing OpenType feature APIs.

Run with the QGIS Python (fontTools ships with matplotlib):
    & "C:\\Program Files\\QGIS 3.44.4\\bin\\python-qgis.bat" scripts\\build_fonts.py <variable-font.ttf>
"""

import os
import sys

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

WEIGHTS = {
    200: "ExtraLight",
    300: "Light",
    400: "Regular",
    500: "Medium",
    600: "SemiBold",
    700: "Bold",
    800: "ExtraBold",
}


_TNUM_DIGITS = {
    0x0030: "zero.tf",
    0x0031: "one.tf",
    0x0032: "two.tf",
    0x0033: "three.tf",
    0x0034: "four.tf",
    0x0035: "five.tf",
    0x0036: "six.tf",
    0x0037: "seven.tf",
    0x0038: "eight.tf",
    0x0039: "nine.tf",
}


def _merge_tnum_into_ccmp(font: TTFont) -> None:
    glyph_set = set(font.getGlyphOrder())
    for table in font["cmap"].tables:
        if hasattr(table, "cmap") and isinstance(table.cmap, dict):
            for codepoint, tf_glyph in _TNUM_DIGITS.items():
                if codepoint in table.cmap and tf_glyph in glyph_set:
                    table.cmap[codepoint] = tf_glyph
    gsub = font["GSUB"].table
    records = gsub.FeatureList.FeatureRecord
    tnum_lookups: list[int] = []
    for rec in records:
        if rec.FeatureTag == "tnum":
            for idx in rec.Feature.LookupListIndex:
                if idx not in tnum_lookups:
                    tnum_lookups.append(idx)
    if not tnum_lookups:
        return
    for rec in records:
        if rec.FeatureTag == "ccmp":
            for idx in tnum_lookups:
                if idx not in rec.Feature.LookupListIndex:
                    rec.Feature.LookupListIndex.append(idx)
            rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)


def _rename(font: TTFont, weight: int, style: str) -> None:
    family = "Plus Jakarta Sans"
    rb_family = family if style in ("Regular", "Bold") else f"{family} {style}"
    rb_sub = "Bold" if style == "Bold" else "Regular"
    full = f"{family} {style}"
    ps = f"PlusJakartaSans-{style}"
    is_bold_face = style == "Bold"
    name_tbl = font["name"]
    name_tbl.removeNames(nameID=25)
    for plat_id, enc_id, lang_id in ((3, 1, 0x0409),):
        name_tbl.setName(rb_family, 1, plat_id, enc_id, lang_id)
        name_tbl.setName(rb_sub, 2, plat_id, enc_id, lang_id)
        name_tbl.setName(f"2.090;AIGIS;{ps}", 3, plat_id, enc_id, lang_id)
        name_tbl.setName(full, 4, plat_id, enc_id, lang_id)
        name_tbl.setName("Version 2.090;tnum", 5, plat_id, enc_id, lang_id)
        name_tbl.setName(ps, 6, plat_id, enc_id, lang_id)
        name_tbl.setName(family, 16, plat_id, enc_id, lang_id)
        name_tbl.setName(style, 17, plat_id, enc_id, lang_id)
    font["head"].fontRevision = 2.09
    font["OS/2"].usWeightClass = weight
    if is_bold_face:
        font["head"].macStyle = (font["head"].macStyle | 0x01) & ~0x02
        font["OS/2"].fsSelection = (font["OS/2"].fsSelection | 0x20) & ~0x40
    else:
        font["head"].macStyle = font["head"].macStyle & ~0x01
        font["OS/2"].fsSelection = (font["OS/2"].fsSelection | 0x40) & ~0x20
    if "STAT" in font:
        del font["STAT"]


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = sys.argv[1]
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "aigis", "fonts")
    os.makedirs(out_dir, exist_ok=True)
    for weight, style in WEIGHTS.items():
        font = TTFont(src)
        inst = instancer.instantiateVariableFont(font, {"wght": weight}, inplace=False)
        _merge_tnum_into_ccmp(inst)
        _rename(inst, weight, style)
        dest = os.path.join(out_dir, f"PlusJakartaSans-{style}.ttf")
        inst.save(dest)
        print("wrote", dest, os.path.getsize(dest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
