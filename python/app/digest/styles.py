import html


class PlainStyle:
    def escape(self, text: str) -> str:
        return text

    def bold(self, text: str) -> str:
        return text

    def code(self, text: str) -> str:
        return text

    def link(self, title: str, url: str) -> str:
        return f"{title}\n   {url}" if url else title


class HtmlStyle(PlainStyle):
    def escape(self, text: str) -> str:
        return html.escape(text, quote=False)

    def bold(self, text: str) -> str:
        return f"<b>{text}</b>"

    def code(self, text: str) -> str:
        return f"<code>{text}</code>"

    def link(self, title: str, url: str) -> str:
        return f'<a href="{html.escape(url)}">{title}</a>' if url else title
