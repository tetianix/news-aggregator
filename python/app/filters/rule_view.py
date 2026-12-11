from dataclasses import dataclass
from typing import List

from app.filters.rule_parser import AND, NOT, OR, RuleParser, is_word

FIELD_LABELS = {"keyword": "", "source": "сайт", "author": "автор", "tag": "тег", "from": "з", "to": "до"}


@dataclass
class RuleChip:
    value: str
    label: str = ""
    excluded: bool = False

    def __str__(self) -> str:
        sign = "−" if self.excluded else "+"
        return f"{sign} {self.label + ' ' if self.label else ''}{self.value}"


def rule_chips(expression: str) -> List[RuleChip]:
    chips: List[RuleChip] = []
    negated = [False]
    pending = False
    for token in RuleParser._tokenize(expression):
        if is_word(token, NOT):
            pending = not pending
            continue
        if is_word(token, AND | OR):
            continue
        if token == "(":
            negated.append(negated[-1] != pending)
            pending = False
            continue
        if token == ")":
            if len(negated) > 1:
                negated.pop()
            continue
        label, value = "", token
        if ":" in token and not token.startswith('"'):
            prefix, rest = token.split(":", 1)
            if prefix.lower() in FIELD_LABELS:
                label, value = FIELD_LABELS[prefix.lower()], rest
        chips.append(RuleChip(value.strip('"'), label, negated[-1] != pending))
        pending = False
    return chips
