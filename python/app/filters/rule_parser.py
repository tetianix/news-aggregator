import re
from datetime import datetime
from typing import List, Optional

TOKEN = re.compile(r'\s*(\(|\)|[^\s()":]+:"[^"]*"|"[^"]*"|[^\s()]+)')
AND = {"AND", "І"}
OR = {"OR", "АБО"}
NOT = {"NOT", "НЕ"}
QUOTED = re.compile(r'"[^"]*"|[^\s":]+:"[^"]*"')
FIELDS = {"keyword", "source", "author", "tag", "from", "to"}


class RuleSyntaxError(ValueError):
    pass


def is_word(token: Optional[str], words: set) -> bool:
    return token is not None and token.upper() in words


class RuleParser:
    def parse(self, expression: str) -> dict:
        return RuleParser()._parse_expression(expression)

    def _parse_expression(self, expression: str) -> dict:
        self._tokens = self._tokenize(expression)
        self._pos = 0
        if not self._tokens:
            raise RuleSyntaxError("Правило порожнє")
        try:
            node = self._parse_or()
        except RecursionError:
            raise RuleSyntaxError("Забагато вкладених дужок") from None
        if self._peek() is not None:
            raise RuleSyntaxError(f"Зайве «{self._peek()}» у правилі")
        return node

    @staticmethod
    def _tokenize(expression: str) -> List[str]:
        tokens = []
        position = 0
        expression = expression.strip()
        while position < len(expression):
            match = TOKEN.match(expression, position)
            if not match:
                raise RuleSyntaxError(f"Не вдалося розібрати правило біля «{expression[position:]}»")
            tokens.append(match.group(1))
            position = match.end()
        return tokens

    def _peek(self) -> Optional[str]:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _next(self) -> str:
        token = self._peek()
        if token is None:
            raise RuleSyntaxError("Правило обривається")
        self._pos += 1
        return token

    def _parse_or(self) -> dict:
        rules = [self._parse_and()]
        while is_word(self._peek(), OR):
            self._next()
            rules.append(self._parse_and())
        return rules[0] if len(rules) == 1 else {"type": "or", "rules": rules}

    def _parse_and(self) -> dict:
        rules = [self._parse_not()]
        while self._peek() is not None and not is_word(self._peek(), OR) and self._peek() != ")":
            if is_word(self._peek(), AND):
                self._next()
            rules.append(self._parse_not())
        return rules[0] if len(rules) == 1 else {"type": "and", "rules": rules}

    def _parse_not(self) -> dict:
        if is_word(self._peek(), NOT):
            self._next()
            return {"type": "not", "rule": self._parse_not()}
        return self._parse_primary()

    def _parse_primary(self) -> dict:
        token = self._next()
        if token == "(":
            node = self._parse_or()
            if self._next() != ")":
                raise RuleSyntaxError("Не закрита дужка")
            return node
        if token == ")" or is_word(token, AND | OR):
            raise RuleSyntaxError(f"Неочікуване «{token}» у правилі")
        return self._condition(token)

    @staticmethod
    def _condition(token: str) -> dict:
        if token.count('"') % 2:
            raise RuleSyntaxError(f"Не закриті лапки в «{token}»")
        if '"' in token and not QUOTED.fullmatch(token):
            raise RuleSyntaxError(f"Лапки мають охоплювати все слово: «{token}»")
        field, value = "keyword", token
        if ":" in token and not token.startswith('"'):
            prefix, rest = token.split(":", 1)
            if prefix.lower() in FIELDS:
                field, value = prefix.lower(), rest
            elif prefix.isalpha() and rest:
                raise RuleSyntaxError(f"Невідоме поле «{prefix}:». Є source:, author:, tag:, from:, to:, "
                                      f"а слово з двокрапкою візьми в лапки")
        value = value.strip('"').strip()
        if not value:
            raise RuleSyntaxError(f"Порожня умова «{token}»")
        if field in ("from", "to"):
            try:
                if not value.isascii():
                    raise ValueError
                value = datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
            except ValueError:
                raise RuleSyntaxError(f"Дата має бути у форматі РРРР-ММ-ДД: «{value}»") from None
        return {"type": field, "value": value.lower()}
