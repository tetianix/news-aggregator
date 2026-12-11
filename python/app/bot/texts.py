from app.cache.stats import UserSummary
from app.cache.users import Subscriber
from app.filters.rule_view import rule_chips

HELP = """Я збираю новини з кількох сайтів, відбираю ті, що підходять під твоє правило, прибираю повтори і надсилаю дайджест.

Найчастіше потрібне є в кнопках унизу. Або команди:

/digest — дайджест прямо зараз
/rule — твоє правило відбору
/sources — з яких сайтів брати новини
/period — як часто надсилати: щодня чи щотижня
/time 09:00 — о котрій надсилати (/time off — будь-коли)
/group — групувати новини за сайтами чи за темами
/stats — твоя статистика за тиждень
/settings — що зараз налаштовано
/stop — відписатися

Приклади правил:
<code>/rule python OR ШІ</code>
<code>/rule (python OR AI) AND NOT політика</code>
<code>/rule source:DOU tag:python</code>
<code>/rule "machine learning" from:2026-12-01</code>"""


def welcome(name: str) -> str:
    greeting = f"Привіт, {escape(name)}!" if name else "Привіт!"
    return f"{greeting} Ти підписався на Feedwise.\n\n{HELP}"


def rule_summary(rule: str) -> str:
    if not rule.strip():
        return "Правило ще не задано, тому приходять усі новини.\n"
    chips = "  ".join(escape(str(chip)).replace(" ", "\u00a0") for chip in rule_chips(rule))
    return f"<blockquote>{chips or escape(rule)}</blockquote>"


def empty_digest(subscriber: Subscriber) -> str:
    period = "день" if subscriber.period == "day" else "тиждень"
    lines = [f"За {period} за твоїм правилом нічого не знайшлося.", rule_summary(subscriber.rule)]
    if subscriber.period == "day":
        lines.append("Можна збирати дайджест за тиждень: /period")
    if len(rule_chips(subscriber.rule)) > 1 and " or " not in f" {subscriber.rule.lower()} ":
        lines.append("Слова через пробіл мають бути в новині всі разом. Щоб підходило будь-яке, пиши між ними OR, "
                     "а точну фразу бери в лапки.")
    lines.append("Змінити правило: /rule")
    return "\n".join(lines)


def settings(subscriber: Subscriber) -> str:
    often = "щодня" if subscriber.period == "day" else "щотижня"
    when = f" о {subscriber.send_time}" if subscriber.send_time else ""
    state = (f"Дайджест приходить {often}{when}." if subscriber.active
             else "Підписку зупинено. Напиши /start, щоб відновити.")
    return f"⚙️ <b>Налаштування</b>\n{rule_summary(subscriber.rule)}{state}"


def stats(summary: UserSummary) -> str:
    if not summary.digests:
        return "Поки немає статистики. Отримай перший дайджест через /digest, і тут з'являться цифри."
    lines = [
        "📊 <b>Твій тиждень з Feedwise</b>",
        "",
        f"📰 Дайджестів: {summary.digests}, новин у них: {summary.articles}",
        f"🧹 Бот переглянув {summary.considered} новин і відсіяв {summary.filtered_share}%",
    ]
    if summary.minutes_saved:
        lines.append(f"⏱ Зекономлено приблизно {summary.minutes_saved} хв")
    if summary.duplicates:
        lines.append(f"🔁 Прибрано повторів: {summary.duplicates}")
    if summary.rising_word:
        lines.append(f"🔥 Тема тижня: <b>{escape(summary.rising_word)}</b>")
    if summary.words:
        lines.append("🔑 Часто згадують: " + " · ".join(escape(word) for word, _ in summary.words))
    if summary.per_source:
        lines.append("🗂 Звідки найбільше: " + " · ".join(f"{escape(name)} — {count}" for name, count in summary.per_source))
    if summary.first_sources:
        leader, wins = summary.first_sources[0]
        total = sum(count for _, count in summary.first_sources)
        lines.append(f"🏁 Пише першим: <b>{escape(leader)}</b> ({wins} з {total} спільних новин)")
    return "\n".join(lines)


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
