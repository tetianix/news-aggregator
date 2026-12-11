import html
import io
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

from app.digest.digest import Digest

FONTS = Path(__file__).resolve().parent.parent / "fonts"
WIDTH, HEIGHT = 1080, 1080
PAD = 76
BASE = (29, 24, 56)
GLOWS = [((75, 63, 176), (0.0, 0.0), (1.2, 0.9), 0.62), ((36, 82, 125), (1.0, 1.0), (0.9, 0.8), 0.58)]
WHITE = (255, 255, 255)
MUTED = (218, 224, 255)
PERIOD_DAYS = {"тиждень": 7}
MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня",
          "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"]
SHOWN = 3


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"Montserrat-{weight}.ttf"), size)


GLYPHS: Dict[Tuple[str, float, str], bool] = {}


def has_glyph(current: ImageFont.FreeTypeFont, letter: str) -> bool:
    key = (current.path, current.size, letter)
    if key not in GLYPHS:
        mask = current.getmask(letter)
        GLYPHS[key] = mask.size[1] > 0 or letter.isspace()
    return GLYPHS[key]


def drawable(text: str, current: ImageFont.FreeTypeFont) -> str:
    kept = "".join(letter for letter in text.replace("−", "-") if has_glyph(current, letter))
    return " ".join(kept.split())


def plural(count: int, one: str, few: str, many: str) -> str:
    tens = count % 100
    if 10 < tens < 20:
        return many
    if count % 10 == 1:
        return one
    if 1 < count % 10 < 5:
        return few
    return many


def date_title(end: datetime, days: int) -> str:
    start = end - timedelta(days=days - 1)
    if days == 1:
        return f"{end.day} {MONTHS[end.month - 1]}"
    if start.month == end.month:
        return f"{start.day}–{end.day} {MONTHS[end.month - 1]}"
    return f"{start.day} {MONTHS[start.month - 1]} – {end.day} {MONTHS[end.month - 1]}"


def caption(digest: Digest) -> str:
    when = f"за {digest.period}" if digest.period else ""
    title = html.escape(f"Дайджест {when}".strip(), quote=False)
    return f"<b>{title}</b> · {digest.total} {plural(digest.total, 'новина', 'новини', 'новин')}"


class DigestCover:
    def render(self, digest: Digest) -> bytes:
        image = self._background()
        draw = ImageDraw.Draw(image)
        kicker = f"FEEDWISE · ДАЙДЖЕСТ ЗА {digest.period.upper()}" if digest.period else "FEEDWISE · ДАЙДЖЕСТ"
        draw.text((PAD, PAD), kicker, font=font("Bold", 30), fill=WHITE)
        total = digest.total
        headline = date_title(digest.created, PERIOD_DAYS.get(digest.period, 1))
        size = 130
        while size > 70 and draw.textlength(headline, font=font("Bold", size)) > WIDTH - 2 * PAD:
            size -= 10
        draw.text((PAD - 6, 170), headline, font=font("Bold", size), fill=WHITE)
        meta = f"{total} {plural(total, 'новина', 'новини', 'новин')}" if total else "нічого нового за твоїм правилом"
        if digest.duplicates:
            meta += f" · прибрано {digest.duplicates} {plural(digest.duplicates, 'дублікат', 'дублікати', 'дублікатів')}"
        draw.text((PAD, 370), meta, font=font("SemiBold", 34), fill=MUTED)
        self._rows(draw, digest, 480)
        rest = len(digest.articles) - SHOWN
        footer = f"Ще {rest} {plural(rest, 'новина', 'новини', 'новин')}, картинки і статистика у застосунку" if rest > 0 else "Картинки і статистика у застосунку"
        draw.text((PAD, HEIGHT - PAD - 30), footer, font=font("Medium", 28), fill=MUTED)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        return buffer.getvalue()

    @staticmethod
    def _background() -> Image.Image:
        image = Image.new("RGB", (WIDTH, HEIGHT), BASE)
        for color, (cx, cy), (rx, ry), reach in GLOWS:
            size = (round(2 * rx * WIDTH), round(2 * ry * HEIGHT))
            mask = Image.radial_gradient("L").resize(size).point(lambda v: round(max(0.0, 1 - v / 255 / reach) * 255))
            layer = Image.new("L", (WIDTH, HEIGHT), 0)
            layer.paste(mask, (round(cx * WIDTH - size[0] / 2), round(cy * HEIGHT - size[1] / 2)))
            image = Image.composite(Image.new("RGB", (WIDTH, HEIGHT), color), image, layer)
        return image

    def _rows(self, draw: ImageDraw.ImageDraw, digest: Digest, y: int) -> None:
        title_font, source_font = font("Bold", 38), font("Medium", 27)
        for number, article in enumerate(digest.in_order()[:SHOWN], 1):
            if y > HEIGHT - 260:
                break
            draw.text((PAD, y - 2), str(number), font=font("Bold", 44), fill=WHITE)
            title = drawable(article.title, title_font) or "(без назви)"
            for line in self._wrap(draw, title, title_font, 2, WIDTH - PAD - 140):
                draw.text((140, y), line, font=title_font, fill=WHITE)
                y += 47
            source = drawable(article.source + (f" · також на {', '.join(article.also_in)}" if article.also_in else ""), source_font)
            draw.text((140, y + 2), self._fit(draw, source, source_font, WIDTH - PAD - 140), font=source_font, fill=MUTED)
            y += 72

    @staticmethod
    def _wrap(draw: ImageDraw.ImageDraw, text: str, current: ImageFont.FreeTypeFont, limit: int,
              width: int = WIDTH - 2 * PAD) -> List[str]:
        lines: List[str] = []
        line = ""
        for word in text.split():
            candidate = f"{line} {word}".strip()
            if draw.textlength(candidate, font=current) <= width or not line:
                line = candidate
                continue
            lines.append(line)
            line = word
        lines.append(line)
        if len(lines) > limit:
            lines = lines[:limit]
            lines[-1] += "…"
        return [DigestCover._fit(draw, item, current, width) for item in lines]

    @staticmethod
    def _fit(draw: ImageDraw.ImageDraw, text: str, current: ImageFont.FreeTypeFont, width: int) -> str:
        if draw.textlength(text, font=current) <= width:
            return text
        text = text.rstrip("…")
        while text and draw.textlength(text + "…", font=current) > width:
            text = text[:-1].rstrip()
        return text + "…"
