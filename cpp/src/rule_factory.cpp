#include "rule_factory.h"

#include <stdexcept>
#include <string>

#include "composite_rule.h"
#include "field_rule.h"
#include "keyword_rule.h"

namespace {

bool is_date(const std::string& value) {
    if (value.size() != 10 || value[4] != '-' || value[7] != '-') {
        return false;
    }
    for (size_t i : {0, 1, 2, 3, 5, 6, 8, 9}) {
        if (value[i] < '0' || value[i] > '9') {
            return false;
        }
    }
    int month = std::stoi(value.substr(5, 2));
    int day = std::stoi(value.substr(8, 2));
    return month >= 1 && month <= 12 && day >= 1 && day <= 31;
}

}

std::unique_ptr<Rule> RuleFactory::create(const nlohmann::json& node, int depth) const {
    if (depth > max_depth) {
        throw std::invalid_argument("rule is nested too deeply");
    }
    std::string type = node.at("type").get<std::string>();

    if (type == "and" || type == "or") {
        std::unique_ptr<CompositeRule> rule;
        if (type == "and") {
            rule = std::make_unique<AndRule>();
        } else {
            rule = std::make_unique<OrRule>();
        }
        for (const auto& child : node.at("rules")) {
            rule->add(create(child, depth + 1));
        }
        return rule;
    }
    if (type == "not") {
        return std::make_unique<NotRule>(create(node.at("rule"), depth + 1));
    }

    std::string value = node.at("value").get<std::string>();
    if (type == "keyword") {
        return std::make_unique<KeywordRule>(value);
    }
    if (type == "source") {
        return std::make_unique<SourceRule>(value);
    }
    if (type == "tag") {
        return std::make_unique<TagRule>(value);
    }
    if (type == "author") {
        return std::make_unique<AuthorRule>(value);
    }
    if ((type == "from" || type == "to") && !is_date(value)) {
        throw std::invalid_argument("date must look like YYYY-MM-DD: " + value);
    }
    if (type == "from") {
        return std::make_unique<DateRule>(DateRule::Bound::From, value);
    }
    if (type == "to") {
        return std::make_unique<DateRule>(DateRule::Bound::To, value);
    }
    throw std::invalid_argument("unknown rule type: " + type);
}
