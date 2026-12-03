#include "deduplicator.h"

#include <algorithm>
#include <iterator>
#include <numeric>
#include <stdexcept>

#include "text_utils.h"

Shingler::Shingler(size_t size) : size_(size) {
    if (size_ == 0) {
        throw std::invalid_argument("shingle size must be positive");
    }
}

std::set<std::string> Shingler::shingles(const std::vector<std::string>& words) const {
    std::set<std::string> result;
    if (words.empty()) {
        return result;
    }
    size_t size = std::min(size_, words.size());
    for (size_t start = 0; start + size <= words.size(); ++start) {
        std::string shingle = words[start];
        for (size_t i = 1; i < size; ++i) {
            shingle += ' ';
            shingle += words[start + i];
        }
        result.insert(std::move(shingle));
    }
    return result;
}

double jaccard(const std::set<std::string>& first, const std::set<std::string>& second) {
    if (first.empty() && second.empty()) {
        return 0.0;
    }
    std::vector<std::string> common;
    std::set_intersection(first.begin(), first.end(), second.begin(), second.end(), std::back_inserter(common));
    double united = static_cast<double>(first.size() + second.size() - common.size());
    return static_cast<double>(common.size()) / united;
}

namespace {

class DisjointSets {
public:
    explicit DisjointSets(size_t count) : parent_(count) {
        std::iota(parent_.begin(), parent_.end(), 0);
    }

    size_t find(size_t item) {
        while (parent_[item] != item) {
            parent_[item] = parent_[parent_[item]];
            item = parent_[item];
        }
        return item;
    }

    void unite(size_t first, size_t second) {
        size_t a = find(first);
        size_t b = find(second);
        if (a != b) {
            parent_[std::max(a, b)] = std::min(a, b);
        }
    }

private:
    std::vector<size_t> parent_;
};

}

Deduplicator::Deduplicator(size_t shingle_size, double threshold) : shingler_(shingle_size), threshold_(threshold) {
    if (threshold_ <= 0.0 || threshold_ > 1.0) {
        throw std::invalid_argument("threshold must be in (0, 1]");
    }
}

std::vector<std::vector<std::string>> Deduplicator::group(std::vector<Article>& articles) const {
    std::vector<std::set<std::string>> sets;
    sets.reserve(articles.size());
    for (auto& article : articles) {
        if (article.words.empty()) {
            article.words = split_words(article.text);
        }
        sets.push_back(shingler_.shingles(article.words));
    }

    DisjointSets groups(articles.size());
    for (size_t i = 0; i < articles.size(); ++i) {
        for (size_t j = i + 1; j < articles.size(); ++j) {
            if (jaccard(sets[i], sets[j]) >= threshold_) {
                groups.unite(i, j);
            }
        }
    }

    std::vector<std::vector<std::string>> result;
    std::vector<long> index_of_root(articles.size(), -1);
    for (size_t i = 0; i < articles.size(); ++i) {
        size_t root = groups.find(i);
        if (index_of_root[root] < 0) {
            index_of_root[root] = static_cast<long>(result.size());
            result.emplace_back();
        }
        result[index_of_root[root]].push_back(articles[i].id);
    }
    return result;
}
