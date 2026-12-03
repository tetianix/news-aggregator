#include "rule_engine.h"

#include "text_utils.h"

std::vector<std::string> RuleEngine::filter(std::vector<Article>& articles, const Rule& rule) const {
    std::vector<std::string> matched;
    for (auto& article : articles) {
        if (article.words.empty()) {
            article.words = split_words(article.text);
        }
        if (rule.matches(article)) {
            matched.push_back(article.id);
        }
    }
    return matched;
}
