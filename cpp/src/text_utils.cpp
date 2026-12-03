#include "text_utils.h"

namespace {

bool is_apostrophe(char32_t code) {
    return code == U'\'' || code == U'’' || code == U'ʼ';
}

bool is_word_char(char32_t code) {
    if (code < 0x80) {
        return (code >= U'a' && code <= U'z') || (code >= U'A' && code <= U'Z') ||
               (code >= U'0' && code <= U'9') || code == U'+' || code == U'#' || code == U'_';
    }
    return (code >= 0x00C0 && code <= 0x024F && code != 0x00D7 && code != 0x00F7) ||
           (code >= 0x0400 && code <= 0x052F) || is_apostrophe(code);
}

char32_t decode(const std::string& text, size_t& pos) {
    unsigned char first = static_cast<unsigned char>(text[pos]);
    int length = first < 0x80 ? 1 : (first >> 5) == 0x6 ? 2 : (first >> 4) == 0xE ? 3 : (first >> 3) == 0x1E ? 4 : 1;
    if (pos + length > text.size()) {
        length = 1;
    }
    char32_t code = length == 1 ? first : first & (0xFF >> (length + 1));
    for (int i = 1; i < length; ++i) {
        code = (code << 6) | (static_cast<unsigned char>(text[pos + i]) & 0x3F);
    }
    pos += length;
    return code;
}

void push_word(std::vector<std::string>& words, const std::string& text, size_t start, size_t end) {
    while (start < end) {
        size_t next = start;
        if (!is_apostrophe(decode(text, next))) {
            break;
        }
        start = next;
    }
    while (start < end) {
        size_t last = end - 1;
        while (last > start && (static_cast<unsigned char>(text[last]) & 0xC0) == 0x80) {
            --last;
        }
        size_t next = last;
        if (!is_apostrophe(decode(text, next))) {
            break;
        }
        end = last;
    }
    if (start < end) {
        words.push_back(text.substr(start, end - start));
    }
}

}

std::vector<std::string> split_words(const std::string& text) {
    std::vector<std::string> words;
    size_t pos = 0;
    size_t word_start = std::string::npos;
    while (pos < text.size()) {
        size_t char_start = pos;
        char32_t code = decode(text, pos);
        if (is_word_char(code)) {
            if (word_start == std::string::npos) {
                word_start = char_start;
            }
        } else if (word_start != std::string::npos) {
            push_word(words, text, word_start, char_start);
            word_start = std::string::npos;
        }
    }
    if (word_start != std::string::npos) {
        push_word(words, text, word_start, text.size());
    }
    return words;
}
