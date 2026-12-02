#include "protocol.h"

#include <cerrno>
#include <fstream>
#include <iterator>
#include <map>
#include <system_error>

namespace dicom::device {
namespace {

[[noreturn]] void invalid() {
    throw std::system_error(EINVAL, std::generic_category(), "invalid outbox record");
}

class JsonObject {
public:
    explicit JsonObject(std::string_view input) : input_(input) {}

    std::map<std::string, std::string> read(bool allow_numbers = false) {
        expect('{');
        std::map<std::string, std::string> fields;
        if (!consume('}')) {
            do {
                auto key = string();
                expect(':');
                skip_space();
                auto value = allow_numbers && !input_.empty() && input_.front() != '"'
                    ? integer() : string();
                if (!fields.emplace(std::move(key), std::move(value)).second) invalid();
            } while (consume(','));
            expect('}');
        }
        skip_space();
        if (!input_.empty()) invalid();
        return fields;
    }

private:
    void skip_space() {
        const auto start = input_.find_first_not_of(" \r\n\t");
        input_.remove_prefix(start == std::string_view::npos ? input_.size() : start);
    }

    bool consume(char expected) {
        skip_space();
        if (input_.empty() || input_.front() != expected) return false;
        input_.remove_prefix(1);
        return true;
    }

    void expect(char expected) {
        if (!consume(expected)) invalid();
    }

    unsigned char next() {
        if (input_.empty()) invalid();
        const auto byte = static_cast<unsigned char>(input_.front());
        input_.remove_prefix(1);
        return byte;
    }

    std::uint32_t hex_quad() {
        std::uint32_t codepoint = 0;
        for (int i = 0; i < 4; ++i) {
            const auto n = next();
            codepoint <<= 4;
            if (n >= '0' && n <= '9') codepoint |= n - '0';
            else if (n >= 'a' && n <= 'f') codepoint |= n - 'a' + 10;
            else if (n >= 'A' && n <= 'F') codepoint |= n - 'A' + 10;
            else invalid();
        }
        return codepoint;
    }

    static void append_utf8(std::string& out, std::uint32_t point) {
        if (point < 0x80) {
            out += static_cast<char>(point);
            return;
        }
        const int tail = point < 0x800 ? 1 : point < 0x10000 ? 2 : 3;
        const unsigned char prefixes[] = {0, 0xc0, 0xe0, 0xf0};
        out += static_cast<char>(prefixes[tail] | (point >> (6 * tail)));
        for (int i = tail - 1; i >= 0; --i) {
            out += static_cast<char>(0x80 | ((point >> (6 * i)) & 0x3f));
        }
    }

    void unicode_escape(std::string& out) {
        auto point = hex_quad();
        if (point >= 0xd800 && point <= 0xdbff) {
            if (next() != '\\' || next() != 'u') invalid();
            const auto low = hex_quad();
            if (low < 0xdc00 || low > 0xdfff) invalid();
            point = 0x10000 + ((point - 0xd800) << 10) + low - 0xdc00;
        } else if (point >= 0xdc00 && point <= 0xdfff) {
            invalid();
        }
        append_utf8(out, point);
    }

    void append_raw_utf8(std::string& out, unsigned char lead) {
        if (lead < 0xc2 || lead > 0xf4) invalid();
        const int tail = lead < 0xe0 ? 1 : lead < 0xf0 ? 2 : 3;
        std::uint32_t point = lead & (0x7f >> (tail + 1));
        for (int i = 0; i < tail; ++i) {
            const auto byte = next();
            if ((byte & 0xc0) != 0x80) invalid();
            point = (point << 6) | (byte & 0x3f);
        }
        const std::uint32_t minimum[] = {0, 0x80, 0x800, 0x10000};
        if (point < minimum[tail] || point > 0x10ffff || (point >= 0xd800 && point <= 0xdfff)) invalid();
        append_utf8(out, point);
    }

    void escape(std::string& out) {
        const auto byte = next();
        constexpr std::string_view escapes = "\"\\/bfnrt";
        constexpr std::string_view values = "\"\\/\b\f\n\r\t";
        const auto where = escapes.find(static_cast<char>(byte));
        if (where != std::string_view::npos) out += values[where];
        else if (byte == 'u') unicode_escape(out);
        else invalid();
    }

    std::string string() {
        expect('"');
        std::string out;
        for (auto byte = next(); byte != '"'; byte = next()) {
            if (byte < 0x20) invalid();
            if (byte == '\\') escape(out);
            else if (byte >= 0x80) append_raw_utf8(out, byte);
            else out += static_cast<char>(byte);
        }
        return out;
    }

    std::string integer() {
        const std::size_t start = input_.front() == '-' ? 1 : 0;
        const auto end = input_.find_first_not_of("0123456789", start);
        const auto size = end == std::string_view::npos ? input_.size() : end;
        if (size == start) invalid();
        const std::string token(input_.substr(0, size));
        input_.remove_prefix(size);
        return token;
    }

    std::string_view input_;
};

const std::string& field(const std::map<std::string, std::string>& fields, const char* name) {
    const auto found = fields.find(name);
    if (found == fields.end()) invalid();
    return found->second;
}

bool valid_uid(std::string_view id) {
    return !id.empty() && id.size() <= 64 && id.front() != '.' && id.back() != '.' &&
           id.find("..") == std::string_view::npos &&
           id.find_first_not_of("0123456789.") == std::string_view::npos;
}

}

Submission parse_submission(std::string_view record) {
    if (record.empty() || record.back() != '\n') invalid();
    record.remove_suffix(1);
    if (record.find_first_of("\n\r") != std::string_view::npos) invalid();
    const auto fields = JsonObject(record).read();
    if (fields.size() != 3) invalid();
    Submission job{field(fields, "id"), field(fields, "file_path"), field(fields, "tag_text")};
    if (!valid_uid(job.id) || job.file_path.empty() || job.file_path.front() != '/' ||
        job.file_path.find('\0') != std::string::npos) invalid();
    const auto tags = JsonObject(job.tag_text).read();
    for (const auto& tag : tags) {
        if (tag.first.size() != 8 || tag.first.find_first_not_of("0123456789ABCDEF") != std::string::npos) invalid();
    }
    return job;
}

std::string read_status(const std::filesystem::path& queue) {
    std::map<std::string, std::string> rows;
    for (const auto& entry : std::filesystem::directory_iterator(queue / "jobs")) {
        const auto id = entry.path().filename().string();
        if (id.rfind(".enqueue.", 0) == 0) continue;
        std::ifstream input(entry.path() / "job.json", std::ios::binary);
        if (!input) throw std::system_error(EIO, std::generic_category(), "read outbox status");
        const std::string record{std::istreambuf_iterator<char>(input), {}};
        const auto fields = JsonObject(record).read(true);
        const auto& state = field(fields, "state");
        const auto& attempts = field(fields, "attempts");
        if (!valid_uid(id) || field(fields, "id") != id ||
            (state != "queued" && state != "sending" && state != "sent" && state != "failed") ||
            attempts.empty() || attempts.find_first_not_of("0123456789") != std::string::npos) invalid();
        rows.emplace(id, state + ' ' + attempts + '\n');
    }
    std::string status;
    for (const auto& row : rows) status += row.first + ' ' + row.second;
    return status;
}

}
