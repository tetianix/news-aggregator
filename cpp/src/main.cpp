#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include <httplib.h>
#include <nlohmann/json.hpp>

#include "deduplicator.h"
#include "keyword_rule.h"
#include "rule_engine.h"
#include "rule_factory.h"

using json = nlohmann::json;

namespace {

std::vector<Article> read_articles(const json& body) {
    std::vector<Article> articles;
    for (const auto& item : body.at("articles")) {
        Article article;
        article.id = item.at("id").get<std::string>();
        article.text = item.at("text").get<std::string>();
        article.source = item.value("source", "");
        article.author = item.value("author", "");
        article.published = item.value("published", "");
        articles.push_back(std::move(article));
    }
    return articles;
}

std::string to_text(const json& value) {
    return value.dump(-1, ' ', false, json::error_handler_t::replace);
}

void send_error(httplib::Response& res, const std::exception& error) {
    res.status = 400;
    res.set_content(to_text(json{{"error", error.what()}}), "application/json");
}

}

int main(int argc, char* argv[]) {
    int port = argc > 1 ? std::stoi(argv[1]) : 8080;

    httplib::Server server;
    RuleEngine engine;
    RuleFactory factory;

    server.Get("/health", [](const httplib::Request&, httplib::Response& res) {
        res.set_content(R"({"status":"ok"})", "application/json");
    });

    server.Post("/filter", [&engine, &factory](const httplib::Request& req, httplib::Response& res) {
        try {
            json body = json::parse(req.body);
            std::unique_ptr<Rule> rule;
            if (body.contains("rule")) {
                rule = factory.create(body.at("rule"));
            } else {
                rule = std::make_unique<KeywordRule>(body.at("keyword").get<std::string>());
            }
            std::vector<Article> articles = read_articles(body);

            json result;
            result["matched"] = engine.filter(articles, *rule);
            res.set_content(to_text(result), "application/json");
        } catch (const std::exception& e) {
            send_error(res, e);
        }
    });

    server.Post("/dedup", [](const httplib::Request& req, httplib::Response& res) {
        try {
            json body = json::parse(req.body);
            int shingle_size = body.value("shingle_size", 2);
            if (shingle_size < 1) {
                throw std::invalid_argument("shingle_size must be positive");
            }
            Deduplicator deduplicator(static_cast<size_t>(shingle_size), body.value("threshold", 0.5));
            std::vector<Article> articles = read_articles(body);

            json result;
            result["groups"] = deduplicator.group(articles);
            res.set_content(to_text(result), "application/json");
        } catch (const std::exception& e) {
            send_error(res, e);
        }
    });

    std::cout << "Rule server: http://127.0.0.1:" << port << std::endl;
    server.listen("127.0.0.1", port);
    return 0;
}
