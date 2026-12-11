import unittest

from app.filters.rule_parser import RuleParser, RuleSyntaxError


def keyword(value: str) -> dict:
    return {"type": "keyword", "value": value}


class RuleParserTest(unittest.TestCase):
    def setUp(self):
        self.parser = RuleParser()

    def test_single_word(self):
        self.assertEqual(self.parser.parse("Python"), keyword("python"))

    def test_and_or_not(self):
        rule = self.parser.parse("(python OR ШІ) AND NOT політика")
        self.assertEqual(rule, {
            "type": "and",
            "rules": [
                {"type": "or", "rules": [keyword("python"), keyword("ші")]},
                {"type": "not", "rule": keyword("політика")},
            ],
        })

    def test_ukrainian_operators(self):
        self.assertEqual(self.parser.parse("python АБО ШІ"), self.parser.parse("python OR ШІ"))
        self.assertEqual(self.parser.parse("НЕ python"), {"type": "not", "rule": keyword("python")})

    def test_words_without_operator_mean_and(self):
        self.assertEqual(self.parser.parse("python django"), {"type": "and", "rules": [keyword("python"), keyword("django")]})

    def test_fields_and_quotes(self):
        rule = self.parser.parse('source:"CPython releases" from:2026-11-01 author:hugovk')
        self.assertEqual(rule["rules"], [
            {"type": "source", "value": "cpython releases"},
            {"type": "from", "value": "2026-11-01"},
            {"type": "author", "value": "hugovk"},
        ])

    def test_phrase(self):
        self.assertEqual(self.parser.parse('"machine learning"'), keyword("machine learning"))

    def test_errors(self):
        for expression in ["", "(python", "python AND", "AND python", "python )", "from:2026-13-01"]:
            with self.subTest(expression=expression):
                with self.assertRaises(RuleSyntaxError):
                    self.parser.parse(expression)

    def test_lowercase_operators_and_limits(self):
        self.assertEqual(self.parser.parse("python or rust"), self.parser.parse("python OR rust"))
        self.assertEqual(self.parser.parse("python і не політика"), self.parser.parse("python AND NOT політика"))
        self.assertEqual(self.parser.parse('"or"'), keyword("or"))
        self.assertEqual(self.parser.parse("from:2026-1-5"), {"type": "from", "value": "2026-01-05"})
        for expression in ['"python', 'python"', "(" * 400 + "x" + ")" * 400, "foo:bar", 'x"y"']:
            with self.subTest(expression=expression[:10]):
                with self.assertRaises(RuleSyntaxError):
                    self.parser.parse(expression)


if __name__ == "__main__":
    unittest.main()
