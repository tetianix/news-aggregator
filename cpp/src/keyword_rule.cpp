#include "keyword_rule.h"

#include <algorithm>

#include "text_utils.h"

KeywordRule::KeywordRule(const std::string& keyword) : words_(split_words(keyword)) {}

bool KeywordRule::matches(const Article& article) const {
    if (words_.empty()) {
        return false;
    }
    return std::search(article.words.begin(), article.words.end(), words_.begin(), words_.end()) != article.words.end();
}
