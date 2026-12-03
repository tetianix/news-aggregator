#pragma once

#include <memory>

#include <nlohmann/json.hpp>

#include "rule.h"

class RuleFactory {
public:
    std::unique_ptr<Rule> create(const nlohmann::json& node) const;
};
