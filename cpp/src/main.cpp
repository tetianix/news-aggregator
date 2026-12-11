#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#define CPPHTTPLIB_LISTEN_BACKLOG 128
#include <httplib.h>
#include <nlohmann/json.hpp>

#include "deduplicator.h"
#include "keyword_rule.h"
#include "rule_engine.h"
#include "rule_factory.h"

using json = nlohmann::json;

namespace {

std::vector<Article> read_articles(const json& body) {
    if (!body.at("articles").is_array()) {
        throw std::invalid_argument("articles must be an array");
    }
    std::vector<Article> articles;
    for (const auto& item : body.at("articles")) {
        Article article;
        article.id = item.at("id").get<std::string>();
        article.text = item.at("text").get<std::string>();
        article.source = item.value("source", "");
        article.author = item.value("author", "");
        article.published = item.value("published", "");
        if (item.contains("tags")) {
            article.tags = item.at("tags").get<std::vector<std::string>>();
        }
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
    int port = 8080;
    if (argc > 1) {
        std::string text = argv[1];
        size_t used = 0;
        try {
            port = std::stoi(text, &used);
        } catch (const std::exception&) {
            used = 0;
        }
        if (used != text.size() || port < 1 || port > 65535) {
            std::cerr << "Port must be a number from 1 to 65535" << std::endl;
            return 1;
        }
    }

    httplib::Server server;
    server.set_read_timeout(5);
    server.set_payload_max_length(20 * 1024 * 1024);
    server.new_task_queue = [] { return new httplib::ThreadPool(16, 64); };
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
            json size = body.value("shingle_size", json(2));
            if (!size.is_number_integer() || size.get<long long>() < 1 || size.get<long long>() > 20) {
                throw std::invalid_argument("shingle_size must be an integer from 1 to 20");
            }
            long long shingle_size = size.get<long long>();
            Deduplicator deduplicator(static_cast<size_t>(shingle_size), body.value("threshold", 0.5));
            std::vector<Article> articles = read_articles(body);

            json result;
            result["groups"] = deduplicator.group(articles);
            res.set_content(to_text(result), "application/json");
        } catch (const std::exception& e) {
            send_error(res, e);
        }
    });

    if (!server.bind_to_port("127.0.0.1", port)) {
        std::cerr << "Cannot listen on port " << port << std::endl;
        return 1;
    }
    std::cout << "Rule server: http://127.0.0.1:" << port << std::endl;
    server.listen_after_bind();
    return 0;
}
