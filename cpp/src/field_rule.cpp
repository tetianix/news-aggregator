#include "field_rule.h"

#include <algorithm>
#include <utility>

SourceRule::SourceRule(std::string source) : source_(std::move(source)) {}

bool SourceRule::matches(const Article& article) const {
    return article.source == source_;
}

AuthorRule::AuthorRule(std::string author) : author_(std::move(author)) {}

bool AuthorRule::matches(const Article& article) const {
    return !author_.empty() && article.author.find(author_) != std::string::npos;
}

TagRule::TagRule(std::string tag) : tag_(std::move(tag)) {}

bool TagRule::matches(const Article& article) const {
    return std::find(article.tags.begin(), article.tags.end(), tag_) != article.tags.end();
}

DateRule::DateRule(Bound bound, std::string date) : bound_(bound), date_(std::move(date)) {}

bool DateRule::matches(const Article& article) const {
    if (article.published.size() < date_.size()) {
        return false;
    }
    std::string day = article.published.substr(0, date_.size());
    return bound_ == Bound::From ? day >= date_ : day <= date_;
}
