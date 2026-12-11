#pragma once

#include <string>

#include "rule.h"

class SourceRule : public Rule {
public:
    explicit SourceRule(std::string source);
    bool matches(const Article& article) const override;

private:
    std::string source_;
};

class AuthorRule : public Rule {
public:
    explicit AuthorRule(std::string author);
    bool matches(const Article& article) const override;

private:
    std::string author_;
};

class TagRule : public Rule {
public:
    explicit TagRule(std::string tag);
    bool matches(const Article& article) const override;

private:
    std::string tag_;
};

class DateRule : public Rule {
public:
    enum class Bound { From, To };

    DateRule(Bound bound, std::string date);
    bool matches(const Article& article) const override;

private:
    Bound bound_;
    std::string date_;
};
