import html
from abc import ABC, abstractmethod


def is_web(url: str) -> bool:
    return url.startswith(("https://", "http://"))


class DigestStyle(ABC):
    @abstractmethod
    def escape(self, text: str) -> str:
        pass

    @abstractmethod
    def bold(self, text: str) -> str:
        pass

    @abstractmethod
    def code(self, text: str) -> str:
        pass

    @abstractmethod
    def link(self, title: str, url: str) -> str:
        pass

    @abstractmethod
    def comments(self, url: str) -> str:
        pass


class PlainStyle(DigestStyle):
    def escape(self, text: str) -> str:
        return text

    def bold(self, text: str) -> str:
        return text

    def code(self, text: str) -> str:
        return text

    def link(self, title: str, url: str) -> str:
        return f"{title}\n   {url}" if url else title

    def comments(self, url: str) -> str:
        return ""


class HtmlStyle(DigestStyle):
    def escape(self, text: str) -> str:
        return html.escape(text, quote=False)

    def bold(self, text: str) -> str:
        return f"<b>{text}</b>"

    def code(self, text: str) -> str:
        return f"<code>{text}</code>"

    def link(self, title: str, url: str) -> str:
        return f'<a href="{html.escape(url)}">{title}</a>' if is_web(url) else title

    def comments(self, url: str) -> str:
        return f' · <a href="{html.escape(url)}">💬</a>' if is_web(url) else ""
