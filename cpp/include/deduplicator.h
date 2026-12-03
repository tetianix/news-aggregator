#pragma once

#include <set>
#include <string>
#include <vector>

#include "rule.h"

class Shingler {
public:
    explicit Shingler(size_t size);
    std::set<std::string> shingles(const std::vector<std::string>& words) const;

private:
    size_t size_;
};

double jaccard(const std::set<std::string>& first, const std::set<std::string>& second);

class Deduplicator {
public:
    Deduplicator(size_t shingle_size, double threshold);
    std::vector<std::vector<std::string>> group(std::vector<Article>& articles) const;

private:
    Shingler shingler_;
    double threshold_;
};
