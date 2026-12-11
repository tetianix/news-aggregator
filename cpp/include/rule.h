#pragma once

#include <string>
#include <vector>

struct Article {
    std::string id;
    std::string text;
    std::string source;
    std::string author;
    std::string published;
    std::vector<std::string> tags;
    std::vector<std::string> words;
};

class Rule {
public:
    virtual ~Rule() = default;
    virtual bool matches(const Article& article) const = 0;
};
