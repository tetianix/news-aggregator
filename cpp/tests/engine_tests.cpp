#include <cmath>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "deduplicator.h"
#include "rule_engine.h"
#include "rule_factory.h"
#include "text_utils.h"

namespace {

int failures = 0;

void check(bool condition, const std::string& name) {
    std::cout << (condition ? "[ok]   " : "[fail] ") << name << std::endl;
    if (!condition) {
        ++failures;
    }
}

Article make_article(const std::string& id, const std::string& text) {
    Article article;
    article.id = id;
    article.text = text;
    article.words = split_words(text);
    return article;
}

bool matches(const nlohmann::json& rule_json, const std::string& text) {
    RuleFactory factory;
    auto rule = factory.create(rule_json);
    return rule->matches(make_article("1", text));
}

void test_split_words() {
    auto words = split_words("«ші» змінює python-розробку, c++ і пʼятниця!");
    std::vector<std::string> expected = {"ші", "змінює", "python", "розробку", "c++", "і", "пʼятниця"};
    check(words == expected, "split_words: українські слова, лапки, дефіс, апостроф");
}

void test_keyword_rule() {
    nlohmann::json ai = {{"type", "keyword"}, {"value", "ai"}};
    check(matches(ai, "open ai запустила модель"), "keyword: ціле слово знаходиться");
    check(!matches(ai, "he said it is mainstream"), "keyword: не шукає всередині слова");
    nlohmann::json phrase = {{"type", "keyword"}, {"value", "machine learning"}};
    check(matches(phrase, "курс з machine learning"), "keyword: фраза з кількох слів");
    check(!matches(phrase, "machine and learning"), "keyword: слова фрази мають іти поспіль");
}

void test_composite_rule() {
    nlohmann::json rule = {
        {"type", "and"},
        {"rules", {
            {{"type", "or"}, {"rules", {{{"type", "keyword"}, {"value", "python"}}, {{"type", "keyword"}, {"value", "ші"}}}}},
            {{"type", "not"}, {"rule", {{"type", "keyword"}, {"value", "політика"}}}},
        }},
    };
    check(matches(rule, "вийшов python 3.15"), "(python АБО ші) І НЕ політика: python");
    check(matches(rule, "ші змінює роботу"), "(python АБО ші) І НЕ політика: ші");
    check(!matches(rule, "ші і політика"), "(python АБО ші) І НЕ політика: відкидає політику");
    check(!matches(rule, "зарплати в іт"), "(python АБО ші) І НЕ політика: без ключових слів");
}

void test_field_rules() {
    RuleFactory factory;
    Article article = make_article("1", "текст");
    article.source = "dou";
    article.author = "олена петрук";
    article.published = "2026-11-26";
    check(factory.create({{"type", "source"}, {"value", "dou"}})->matches(article), "source: збігається");
    check(factory.create({{"type", "author"}, {"value", "олена"}})->matches(article), "author: частина імені");
    check(factory.create({{"type", "from"}, {"value", "2026-11-20"}})->matches(article), "from: дата після межі");
    check(!factory.create({{"type", "to"}, {"value", "2026-11-20"}})->matches(article), "to: дата після межі не підходить");
}

void test_rule_engine() {
    std::vector<Article> articles = {make_article("a", "новий python"), make_article("b", "щось інше")};
    RuleFactory factory;
    auto rule = factory.create({{"type", "keyword"}, {"value", "python"}});
    check(RuleEngine().filter(articles, *rule) == std::vector<std::string>{"a"}, "RuleEngine: повертає id тих, що підійшли");
}

void test_jaccard() {
    Shingler shingler(2);
    auto first = shingler.shingles(split_words("вийшов новий python"));
    auto second = shingler.shingles(split_words("новий python вийшов"));
    check(std::fabs(jaccard(first, second) - 1.0 / 3.0) < 1e-9, "jaccard: приклад із записки дає 1/3");
    check(jaccard(first, first) == 1.0, "jaccard: однакові тексти дають 1");
}

void test_deduplicator() {
    std::vector<Article> articles = {
        make_article("1", "google представила нову модель gemini для розробників"),
        make_article("2", "у львові відкрили новий it-хаб"),
        make_article("3", "google представила нову модель gemini для розробників і бізнесу"),
        make_article("4", "погода на вихідні"),
    };
    auto groups = Deduplicator(2, 0.5).group(articles);
    std::vector<std::vector<std::string>> expected = {{"1", "3"}, {"2"}, {"4"}};
    check(groups == expected, "Deduplicator: схожі новини в одній групі, решта окремо");
}

}

int main() {
    test_split_words();
    test_keyword_rule();
    test_composite_rule();
    test_field_rules();
    test_rule_engine();
    test_jaccard();
    test_deduplicator();
    std::cout << (failures == 0 ? "Усі тести пройшли" : "Є помилки: " + std::to_string(failures)) << std::endl;
    return failures == 0 ? 0 : 1;
}
