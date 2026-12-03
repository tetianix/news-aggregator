#pragma once

#include <string>
#include <vector>

#include "rule.h"

class RuleEngine {
public:
    std::vector<std::string> filter(std::vector<Article>& articles, const Rule& rule) const;
};
