"""A single, mobile-friendly PNG rendered directly from the reconciled numbers."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from decimal import Decimal as D
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .performance import ZERO, Report

NAVY, INK, SLATE = "#10253A", "#142B40", "#4C6478"
TEAL, RED, MINT, PEACH = "#116C5D", "#BD373F", "#68E7C3", "#FFAA91"
WHITE, RULE, MIST = "#FFFFFF", "#D9E3E9", "#F0F5F7"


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


@dataclass(frozen=True)
class Step:
    label: str
    start: D
    end: D
    local_return: D | None = None
    currency: str | None = None
    is_total: bool = False

    @property
    def delta(self) -> D:
        return self.end - self.start


def waterfall(report: Report) -> list[Step]:
    """USD stocks, US index ETF, currency translation, EUR investments and EUR total."""
    result = []
    running = ZERO
    rows = sorted(report.rows, key=lambda row: (row.sp500, -abs(row.fixed_contribution)))
    if report.cash.fixed_contribution:
        rows.append(report.cash)
    for currency in ("USD", "EUR"):
        for row in rows:
            if row.currency != currency:
                continue
            following = running + row.fixed_contribution
            result.append(Step(row.symbol, running, following, row.local_return, currency))
            running = following
        if currency == "USD":
            result.append(Step("Bloc US", ZERO, running, currency="USD", is_total=True))
            translated = running + report.change
            result.append(Step("Change", running, translated, currency="EUR"))
            running = translated
    if abs(running - report.eur) * report.initial > D("0.005"):
        raise ValueError("Écart entre le cumul des barres et le rendement du compte.")
    result.append(Step("Total", ZERO, report.eur, currency="EUR", is_total=True))
    return result


def _scale(steps: list[Step]) -> tuple[D, D, D]:
    """About six ticks, at least one tenth of a percentage point apart."""
    levels = [ZERO, *(step.end for step in steps)]
    low, high = min(levels), max(levels)
    target = max((high - low) / 6, D("0.001"))
    unit = D(1).scaleb(target.adjusted())
    tick = next(x * unit for x in (1, 2, 5, 10) if x * unit >= target)
    floor = (low / tick).to_integral_value(rounding=ROUND_FLOOR) * tick
    ceiling = (high / tick).to_integral_value(rounding=ROUND_CEILING) * tick
    return floor, max(ceiling, floor + tick), tick


def render(report: Report, period_label: str = "") -> Image.Image:
    r = report
    steps = waterfall(r)
    left, pad = 172, 58
    width = max(2220, left + len(steps) * 150 + pad)
    right = width - pad
    pitch = (right - left) / len(steps)
    bar_width = min(228, round(pitch * 0.88))
    cash = r.usd_cash
    cash_height = 152 if cash and (cash.opening or cash.closing or cash.income) else 0
    im = Image.new("RGB", (width, 1790 + cash_height), WHITE)
    draw = ImageDraw.Draw(im)

    def label(x, y, value, size=34, color=INK, bold=False, align="l", limit=None, halo=None):
        font = _font(size, bold)
        while limit and font.getlength(value) > limit and size > 14:
            size -= 1
            font = _font(size, bold)
        draw.text(
            (round(x), round(y)),
            value,
            font=font,
            fill=color,
            anchor=align + "m",
            stroke_width=4 if halo else 0,
            stroke_fill=halo,
        )

    def rule(y, color=RULE):
        draw.line((pad, y, right, y), fill=color, width=2)

    def sign(value, dark=False):
        if not value:
            return WHITE if dark else SLATE
        if dark:
            return MINT if value > 0 else PEACH
        return TEAL if value > 0 else RED

    draw.rectangle((0, 0, width, 432), fill=NAVY)
    draw.polygon([(57, 91), (85, 31), (101, 31), (129, 91), (112, 91), (93, 49), (74, 91)], WHITE)
    draw.polygon([(84, 91), (93, 70), (102, 91)], MINT)
    label(150, 60, "AlphaRank", 53, WHITE, True)
    label(490, 61, "CTO   /   " + number(r.final, 0, False) + " €", 44, MINT, True)
    date_text = (
        f"{r.t1:%d/%m/%Y %H:%M}   –   {r.t2:%d/%m/%Y %H:%M}   ·   Paris"
        if r.t1
        else f"{r.start:%d/%m/%Y}   –   {r.end:%d/%m/%Y}"
    )
    label(right, 61, date_text, 45, WHITE, align="r", limit=width * 0.51)
    rule(120, "#365061")
    title = "PROVISOIRE" if r.provisional else "BILAN"
    if period_label:
        title = f"{period_label.upper()}   ·   {title}"
    label(pad, 168, title, 35, PEACH if r.provisional else MINT, True, limit=width * 0.255)
    cols = (width * 0.41, width * 0.60, width * 0.79, right)
    for x, name in zip(cols, ("Portefeuille", "S&P 500", "Écart", "Gain net"), strict=True):
        label(x, 169, name, 40, "#C2D3E1", True, "r")
    for y, unit, value, index, gain, symbol in [
        (250, "En euros", r.eur, r.index_eur, r.final - r.initial, "€"),
        (366, "USD à change constant", r.fixed, r.index_usd, r.fixed_usd_gain, "$"),
    ]:
        label(pad, y, unit, 57, WHITE, True, limit=width * 0.25)
        label(cols[0], y, pct(value, 1), 84, sign(value, True), True, "r", width * 0.135)
        label(cols[1], y, pct(index, 1), 75, WHITE, False, "r", width * 0.17)
        label(
            cols[2],
            y,
            number((value - index) * 100, 1) + " pt",
            69,
            sign(value - index, True),
            True,
            "r",
            width * 0.17,
        )
        label(cols[3], y, number(gain, 2) + " " + symbol, 68, sign(gain, True), True, "r", width * 0.15)
    rule(307, "#2A4359")

    label(pad, 512, "Contribution à la performance", 55, INK, True, limit=width * 0.40)
    label(
        right,
        512,
        "Performance en devise (%)   /   Contribution au CTO (pt)",
        40,
        SLATE,
        align="r",
        limit=width * 0.52,
    )

    floor, ceiling, tick = _scale(steps)

    def ordinate(value):
        return 1328 - round((value - floor) * 700 / (ceiling - floor))

    summary_x = round(left + next(i for i, s in enumerate(steps) if s.is_total) * pitch)
    draw.rectangle((summary_x, 565, right, 1632), fill=MIST)
    for i in range(int((ceiling - floor) / tick) + 1):
        level = floor + i * tick
        y = ordinate(level)
        label(left - 22, y, pct(level, 1, False), 32, SLATE, align="r", limit=left - 42)
        if level == 0:
            draw.line((left, y, right, y), fill="#8597A6", width=3)
        else:
            for x in range(left, right, 18):
                draw.line((x, y, x + 7, y), fill=RULE, width=2)

    for i, step in enumerate(steps):
        x = round(left + pitch * (i + 0.5))
        low, high = sorted((ordinate(step.start), ordinate(step.end)))
        color = sign(step.delta)
        x0, x1 = x - bar_width // 2, x + bar_width // 2
        if i + 1 < len(steps):
            y = ordinate(step.end)
            draw.line((x1, y, round(x + pitch) - bar_width // 2, y), fill="#8FA2B1", width=3)
        draw.rectangle((x0, low, x1, high), fill=color)
        # Keep the actual height of small contributions. Move only the labels.
        has_return = step.local_return is not None
        inside = high - low >= (104 if has_return else 62)
        center = (low + high) / 2
        if not inside:
            offset = 53 if has_return else 32
            center = low - offset if step.delta >= 0 else high + offset
        ink = WHITE if inside else color
        halo = None if inside else (WHITE if x < summary_x else MIST)
        if has_return:
            label(
                x,
                center - 21,
                pct(step.local_return, 1).replace(" ", ""),
                40,
                ink,
                True,
                "m",
                bar_width - 10,
                halo,
            )
        value = number(step.delta * 100, 1) + (" %" if i == len(steps) - 1 else " pt")
        label(
            x,
            center + (22 if has_return else 0),
            value,
            34 if has_return else 40,
            ink,
            not has_return,
            "m",
            bar_width - 10,
            halo,
        )
        label(x, 1476, step.label, 40, INK, True, "m", pitch - 10)
        label(x, 1521, step.currency, 30, SLATE, False, "m", pitch - 10)
        amount = step.delta * r.initial
        if step.currency == "USD":
            amount /= r.opening_rate
        label(
            x,
            1590,
            number(amount, 0) + (" $" if step.currency == "USD" else " €"),
            36,
            color,
            True,
            "m",
            pitch - 10,
        )

    rule(1632)
    if cash_height:
        draw.rectangle((0, 1634, width, 1632 + cash_height), fill=MIST)
        label(pad, 1708, "Liquidités USD", 49, INK, True, limit=width * 0.17)
        for x, title, amount, weight in (
            (width * 0.21, "Début", cash.opening, cash.opening_weight),
            (width * 0.48, "Fin", cash.closing, cash.closing_weight),
        ):
            label(x, 1672, title, 33, SLATE)
            label(
                x,
                1732,
                number(amount, 0, False) + " $   ·   " + pct(weight, 1, False),
                46,
                INK,
                True,
                limit=width * 0.25,
            )
        if cash.income:
            label(width * 0.75, 1672, "Revenus et frais nets", 33, SLATE)
            label(
                width * 0.75,
                1732,
                number(cash.income) + " $",
                46,
                sign(cash.income),
                True,
                limit=width * 0.22,
            )
        else:
            label(width * 0.75, 1672, "Rendement et contribution en USD", 33, SLATE, limit=width * 0.22)
            label(width * 0.75, 1732, "0,0 %   ·   0,0 pt", 46, INK, True)
        rule(1632 + cash_height)
    source = (
        "IBKR MCP · estimation après clôture" if r.provisional else "IBKR Flex · derniers cours de clôture"
    )
    note = "Les points sont rapportés au CTO initial, liquidités incluses."
    if any(row.sp500 for row in r.rows):
        note += " L’ETF S&P 500 est valorisé en USD aux bornes et à chaque opération."
    label(
        pad,
        1682 + cash_height,
        note,
        38,
        SLATE,
        limit=width - 2 * pad,
    )
    label(
        pad,
        1740 + cash_height,
        f"{source}    /    1 $ = {number(r.opening_rate, 5, False)} € puis {number(r.closing_rate, 5, False)} €    /    S&P 500 hors dividendes    /    Calculs avant arrondi",
        35,
        SLATE,
        True,
        limit=width - 2 * pad,
    )
    return im
