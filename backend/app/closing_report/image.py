"""A single, mobile-friendly PNG rendered directly from the reconciled numbers."""

from decimal import ROUND_HALF_UP
from decimal import Decimal as D
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .performance import Report

NAVY, INK, SLATE = "#10253A", "#142B40", "#4C6478"
TEAL, RED, MINT, PEACH = "#007866", "#BA443A", "#68E7C3", "#FFAA91"
WHITE, RULE, MIST = "#FFFFFF", "#D9E3E9", "#F0F5F7"
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
WEEKDAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]


@lru_cache(maxsize=64)
def _font(size: int, bold: bool):
    native = Path("/System/Library/Fonts/HelveticaNeue.ttc")
    if native.exists():
        return ImageFont.truetype(str(native), size, index=1 if bold else 0)
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)


def number(n: D, decimals: int = 2, signed: bool = True) -> str:
    n = n.quantize(D(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "−" if n < 0 else "+" if signed and n else ""
    return sign + f"{abs(n):,.{decimals}f}".replace(",", " ").replace(".", ",")


def pct(n: D | None, decimals: int = 2, signed: bool = True) -> str:
    return "—" if n is None else number(n * 100, decimals, signed) + " %"


def render(report: Report) -> Image.Image:
    r = report
    width, line_height = 1520, 76
    rows = [*r.rows, r.cash]
    first = 739
    bottom = first + len(rows) * line_height
    im = Image.new("RGB", (width, bottom + 302), WHITE)
    draw = ImageDraw.Draw(im)

    def label(x, y, value, size=34, color=INK, bold=False, align="l", limit=None):
        font = _font(size, bold)
        while limit and font.getlength(value) > limit and size > 19:
            size -= 1
            font = _font(size, bold)
        draw.text((x, y), value, font=font, fill=color, anchor=align + "m")

    def rule(y, color=RULE, left=56, right=1464):
        draw.line((left, y, right, y), fill=color, width=2)

    def sign(value, dark=False):
        if not value:
            return WHITE if dark else SLATE
        if dark:
            return MINT if value > 0 else PEACH
        return TEAL if value > 0 else RED

    draw.rectangle((0, 0, width, 438), fill=NAVY)
    draw.polygon([(55, 85), (78, 35), (91, 35), (114, 85), (100, 85), (84, 49), (69, 85)], WHITE)
    draw.polygon([(77, 85), (84, 68), (92, 85)], MINT)
    label(131, 60, "AlphaRank", 43, WHITE, True)
    label(393, 61, "CTO", 31, MINT, True)
    date_text = f"{WEEKDAYS[r.end.weekday()]} {r.end.day} {MONTHS[r.end.month - 1]} {r.end.year}"
    label(1464, 60, date_text, 36, WHITE, align="r")
    rule(117, "#365061")
    label(
        56,
        170,
        "CLÔTURE" if not r.provisional else "PROVISOIRE",
        27,
        MINT if not r.provisional else PEACH,
        True,
    )
    for x, name in [(756, "Portefeuille"), (1110, "S&P 500"), (1464, "Écart")]:
        label(x, 168, name, 34, "#C2D3E1", True, "r")
    for y, unit, value, index in [
        (245, "EUR", r.eur, r.index_eur),
        (361, "USD constants", r.fixed, r.index_usd),
    ]:
        label(56, y, unit, 44, WHITE, True)
        label(756, y, pct(value, 3), 64, sign(value, True), True, "r", 372)
        label(1110, y, pct(index, 3), 54, WHITE, False, "r", 322)
        label(
            1464, y, number((value - index) * 100, 3) + " pt", 52, sign(value - index, True), True, "r", 322
        )
    rule(303, "#2A4359")

    draw.rectangle((0, 439, width, 579), fill=MIST)
    for x, title, value, color in [
        (56, "Valeur du compte", number(r.final, signed=False) + " €", INK),
        (594, "Gain net en euros", number(r.final - r.initial) + " €", sign(r.final - r.initial)),
        (1060, "À change constant", number(r.fixed_usd_gain) + " $", sign(r.fixed_usd_gain)),
    ]:
        label(x, 477, title, 30, SLATE)
        label(x, 535, value, 48, color, True, limit=395)
    label(56, 639, "Contribution par ligne", 45, INK, True)
    label(1464, 641, "En points de performance du CTO", 29, SLATE, align="r")

    # Group performance, actual gains and additive contributions. The bar scale
    # is symmetric around zero and always represents the EUR column.
    for x, title in [
        (56, "Titre"),
        (332, "Poids"),
        (542, "Perf. USD*"),
        (748, "Perf. EUR"),
        (979, "Gain €"),
        (1276, "Pts EUR"),
        (1464, "Pts USD*"),
    ]:
        label(x, 708, title, 29, SLATE, True, "l" if x == 56 else "r")
    rule(first, "#BCCDD7")
    max_delta = max(abs(line.contribution) for line in rows) or D(1)
    for i, row in enumerate(rows):
        top = first + i * line_height
        y = top + line_height // 2
        if row is r.cash:
            draw.rectangle((0, top, width, top + line_height), fill=MIST)
        label(56, y, row.symbol, 34, INK, True, limit=143)
        label(332, y, pct(row.final_weight, 1, False), 33, SLATE, align="r", limit=132)
        label(542, y, pct(row.local_return), 35, sign(row.local_return), align="r", limit=185)
        label(748, y, pct(row.eur_return), 35, sign(row.eur_return), align="r", limit=185)
        label(979, y, number(row.gain), 36, INK, True, "r", 211)
        axis = 1062
        span = round(60 * row.contribution / max_delta)
        if span:
            draw.rectangle(
                (min(axis, axis + span), y - 12, max(axis, axis + span), y + 12), fill=sign(row.contribution)
            )
        draw.line((axis, y - 22, axis, y + 22), fill="#A2B5BF", width=2)
        label(1276, y, number(row.contribution * 100, 3), 34, sign(row.contribution), True, "r", 145)
        label(
            1464,
            y,
            number(row.fixed_contribution * 100, 3),
            34,
            sign(row.fixed_contribution),
            False,
            "r",
            155,
        )
        rule(top + line_height)
    label(56, bottom + 50, "Total", 37, INK, True)
    label(332, bottom + 50, "100 %", 34, INK, True, "r")
    label(542, bottom + 50, pct(r.fixed, 3), 35, sign(r.fixed), True, "r", 185)
    label(748, bottom + 50, pct(r.eur, 3), 35, sign(r.eur), True, "r", 185)
    label(979, bottom + 50, number(r.final - r.initial), 36, INK, True, "r", 211)
    label(1276, bottom + 50, number(r.eur * 100, 3), 34, sign(r.eur), True, "r", 145)
    label(1464, bottom + 50, number(r.fixed * 100, 3), 34, sign(r.fixed), True, "r", 155)
    rule(bottom + 99, "#BCCDD7")
    source = "IBKR MCP · estimations après clôture" if r.provisional else "IBKR Flex · relevés rapprochés"
    notes = [
        f"* USD constants au change du {r.start:%d/%m}, hors conversions. Le rendement en EUR inclut le change.",
        "Poids à la clôture. Performance nette des frais, sur le capital détenu au départ et les achats du jour.",
        "Les liquidités incluent leur effet de change et l’écart de conversion. Les totaux précèdent les arrondis.",
        f"{source}    /    S&P 500 hors dividendes    /    du {r.start:%d/%m} au {r.end:%d/%m/%Y}",
    ]
    for i, note in enumerate(notes):
        label(56, bottom + 137 + 43 * i, note, 29 if i < 3 else 27, SLATE, i == 3, limit=1408)
    return im
