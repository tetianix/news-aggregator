import io
from datetime import timedelta
from pathlib import Path
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.cache.database import now
from app.cache.stats import UserSummary

FONTS = Path(__file__).parent / "fonts"
WIDTH, HEIGHT = 720, 900
PAD = 56
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]
PALETTES = [
    ((43, 16, 85), (117, 151, 222)),
    ((66, 39, 90), (212, 65, 142)),
    ((15, 32, 39), (44, 83, 100)),
    ((29, 43, 31), (63, 143, 91)),
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


class Card:
    def __init__(self, palette: Tuple[tuple, tuple], number: int, total: int):
        self.image = self._background(*palette)
        self.draw = ImageDraw.Draw(self.image)
        self.y = PAD
        self._footer = f"Feedwise · {number} / {total}"

    def tag(self, text: str) -> None:
        self.draw.text((PAD, self.y), text.upper(), font=font(22, True), fill=(255, 255, 255, 190))
        self.y += 60

    def big(self, text: str, size: int = 110) -> None:
        size = self._fit(text, size, True)
        self.draw.text((PAD, self.y), text, font=font(size, True), fill="white")
        self.y += int(size * 1.2)

    def paragraph(self, text: str, size: int = 30) -> None:
        for line in self._wrap(text, font(size)):
            self.draw.text((PAD, self.y), line, font=font(size), fill=(255, 255, 255, 235))
            self.y += int(size * 1.35)
        self.y += 20

    def bars(self, rows: Sequence[Tuple[str, int]], label_width: int = 210) -> None:
        if not rows:
            return
        top = max(count for _, count in rows) or 1
        bar_space = WIDTH - 2 * PAD - label_width - 70
        for label, count in rows:
            self.draw.text((PAD, self.y), self._cut(label, font(26), label_width - 10), font=font(26), fill="white")
            length = max(8, int(bar_space * count / top))
            self.draw.rounded_rectangle((PAD + label_width, self.y + 4, PAD + label_width + length, self.y + 30), 13, fill="white")
            self.draw.text((PAD + label_width + length + 14, self.y), str(count), font=font(26, True), fill="white")
            self.y += 50

    def columns(self, values: List[int], labels: List[str], height: int = 200) -> None:
        top = max(values) or 1
        gap = 14
        width = (WIDTH - 2 * PAD - gap * (len(values) - 1)) / len(values)
        base = self.y + height
        for index, value in enumerate(values):
            x = PAD + index * (width + gap)
            column = max(6, int(height * value / top))
            self.draw.rounded_rectangle((x, base - column, x + width, base), 10, fill=(255, 255, 255, 230))
            self.draw.text((x + width / 2, base + 12), labels[index], font=font(22), fill=(255, 255, 255, 190), anchor="ma")
        self.y = base + 60

    def png(self) -> bytes:
        self.draw.text((PAD, HEIGHT - PAD - 24), self._footer, font=font(22), fill=(255, 255, 255, 150))
        buffer = io.BytesIO()
        self.image.convert("RGB").save(buffer, "PNG")
        return buffer.getvalue()

    @staticmethod
    def _background(start: tuple, end: tuple) -> Image.Image:
        image = Image.new("RGBA", (WIDTH, HEIGHT))
        draw = ImageDraw.Draw(image)
        for y in range(HEIGHT):
            share = y / HEIGHT
            draw.line([(0, y), (WIDTH, y)], fill=tuple(int(a + (b - a) * share) for a, b in zip(start, end)) + (255,))
        glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((WIDTH - 300, -160, WIDTH + 160, 300), fill=(255, 255, 255, 50))
        ImageDraw.Draw(glow).ellipse((-180, HEIGHT - 260, 220, HEIGHT + 140), fill=(255, 255, 255, 35))
        return Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(30)))

    def _fit(self, text: str, size: int, bold: bool) -> int:
        while size > 40 and self.draw.textlength(text, font=font(size, bold)) > WIDTH - 2 * PAD:
            size -= 6
        return size

    def _wrap(self, text: str, current: ImageFont.FreeTypeFont) -> List[str]:
        lines, line = [], ""
        for word in text.split():
            candidate = f"{line} {word}".strip()
            if self.draw.textlength(candidate, font=current) > WIDTH - 2 * PAD and line:
                lines.append(line)
                line = word
            else:
                line = candidate
        return lines + ([line] if line else [])

    def _cut(self, text: str, current: ImageFont.FreeTypeFont, width: int) -> str:
        while text and self.draw.textlength(text, font=current) > width:
            text = text[:-2] + "…" if len(text) > 2 else ""
        return text


class StatsCards:
    def render(self, summary: UserSummary) -> List[bytes]:
        cards = [self._week, self._topic, self._sources, self._first]
        return [build(summary, Card(PALETTES[index], index + 1, len(cards))) for index, build in enumerate(cards)]

    @staticmethod
    def _week(summary: UserSummary, card: Card) -> bytes:
        card.tag("Feedwise · твій тиждень")
        if summary.minutes_saved:
            card.big(f"{summary.minutes_saved} хв")
            card.paragraph(f"зекономлено. Бот переглянув {summary.considered} новин, а тобі показав лише {summary.articles}.")
        else:
            card.big(str(summary.articles))
            card.paragraph(f"новин у {summary.digests} дайджестах. Бот переглянув {summary.considered} і відсіяв {summary.filtered_share}%.")
        today = now().astimezone().date()
        days = [today - timedelta(days=len(summary.daily) - 1 - index) for index in range(len(summary.daily))]
        card.columns(summary.daily, [WEEKDAYS[day.weekday()] for day in days])
        return card.png()

    @staticmethod
    def _topic(summary: UserSummary, card: Card) -> bytes:
        card.tag("Тема тижня")
        word = summary.rising_word or "—"
        card.big(word)
        previous = summary.previous_words.get(word, 0)
        current = dict(summary.words).get(word, 0)
        if previous and current > previous:
            card.paragraph(f"згадок у {current / previous:.1f} раза більше, ніж минулого тижня".replace(".0 ", " "))
        elif current:
            card.paragraph(f"згадали {current} раз(и) за тиждень")
        card.bars(summary.words[:5])
        return card.png()

    @staticmethod
    def _sources(summary: UserSummary, card: Card) -> bytes:
        card.tag("Звідки найбільше")
        if summary.per_source:
            card.big(summary.per_source[0][0], 90)
            card.paragraph(f"{summary.per_source[0][1]} новин з цього сайту потрапили у твої дайджести")
        else:
            card.big("—")
        card.bars(summary.per_source[:5])
        return card.png()

    @staticmethod
    def _first(summary: UserSummary, card: Card) -> bytes:
        card.tag("Хто пише першим")
        if summary.first_sources:
            leader, wins = summary.first_sources[0]
            total = sum(count for _, count in summary.first_sources)
            card.big(leader, 90)
            card.paragraph(f"публікував раніше у {wins} з {total} новин, що були на кількох сайтах")
            card.bars(summary.first_sources)
            card.y += 20
        else:
            card.big("—")
            card.paragraph("Цього тижня однакових новин на різних сайтах ще не було.")
        card.paragraph(f"Прибрано повторів: {summary.duplicates}. Відсіяно {summary.filtered_share}% шуму.", 26)
        return card.png()
