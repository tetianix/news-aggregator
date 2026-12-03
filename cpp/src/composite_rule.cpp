#include "composite_rule.h"

#include <algorithm>
#include <utility>

void CompositeRule::add(std::unique_ptr<Rule> rule) {
    rules_.push_back(std::move(rule));
}

bool AndRule::matches(const Article& article) const {
    return std::all_of(rules_.begin(), rules_.end(),
                       [&article](const std::unique_ptr<Rule>& rule) { return rule->matches(article); });
}

bool OrRule::matches(const Article& article) const {
    return std::any_of(rules_.begin(), rules_.end(),
                       [&article](const std::unique_ptr<Rule>& rule) { return rule->matches(article); });
}

NotRule::NotRule(std::unique_ptr<Rule> rule) : rule_(std::move(rule)) {}

bool NotRule::matches(const Article& article) const {
    return !rule_->matches(article);
}
