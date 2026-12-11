#pragma once

#include <memory>

#include <nlohmann/json.hpp>

#include "rule.h"

class RuleFactory {
public:
    static constexpr int max_depth = 64;

    std::unique_ptr<Rule> create(const nlohmann::json& node, int depth = 0) const;
};
