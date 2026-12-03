#pragma once

#include <string>
#include <vector>

#include "rule.h"

class KeywordRule : public Rule {
public:
    explicit KeywordRule(const std::string& keyword);
    bool matches(const Article& article) const override;

private:
    std::vector<std::string> words_;
};
