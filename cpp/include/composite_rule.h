#pragma once

#include <memory>
#include <vector>

#include "rule.h"

class CompositeRule : public Rule {
public:
    void add(std::unique_ptr<Rule> rule);

protected:
    std::vector<std::unique_ptr<Rule>> rules_;
};

class AndRule : public CompositeRule {
public:
    bool matches(const Article& article) const override;
};

class OrRule : public CompositeRule {
public:
    bool matches(const Article& article) const override;
};

class NotRule : public Rule {
public:
    explicit NotRule(std::unique_ptr<Rule> rule);
    bool matches(const Article& article) const override;

private:
    std::unique_ptr<Rule> rule_;
};
