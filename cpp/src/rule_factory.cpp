#include "rule_factory.h"

#include <stdexcept>
#include <string>

#include "composite_rule.h"
#include "field_rule.h"
#include "keyword_rule.h"

std::unique_ptr<Rule> RuleFactory::create(const nlohmann::json& node) const {
    std::string type = node.at("type").get<std::string>();

    if (type == "and" || type == "or") {
        std::unique_ptr<CompositeRule> rule;
        if (type == "and") {
            rule = std::make_unique<AndRule>();
        } else {
            rule = std::make_unique<OrRule>();
        }
        for (const auto& child : node.at("rules")) {
            rule->add(create(child));
        }
        return rule;
    }
    if (type == "not") {
        return std::make_unique<NotRule>(create(node.at("rule")));
    }

    std::string value = node.at("value").get<std::string>();
    if (type == "keyword") {
        return std::make_unique<KeywordRule>(value);
    }
    if (type == "source") {
        return std::make_unique<SourceRule>(value);
    }
    if (type == "author") {
        return std::make_unique<AuthorRule>(value);
    }
    if (type == "from") {
        return std::make_unique<DateRule>(DateRule::Bound::From, value);
    }
    if (type == "to") {
        return std::make_unique<DateRule>(DateRule::Bound::To, value);
    }
    throw std::invalid_argument("unknown rule type: " + type);
}
