// SPDX-License-Identifier: MIT
// Teaching guide — What it does: Header-only C++17 geographical controller button prompts and WASD+Arrow+Enter keyboard mapper (Universal-Lib #84).
// How it fits: Shared by GPU/shim and native runtime tools; tested by tests/test_universal_cpp_headers.py.
// What to read next: include/universal/env_flag.h and include/universal/pad_prompts.h.
#pragma once

#include <cctype>
#include <cstdint>
#include <string_view>

namespace universal {

// Detected gamepad glyph family for geographical prompt labels.
enum class PadKind : uint8_t {
    Generic = 0,
    PlayStation = 1,
    Xbox = 2,
    Nintendo = 3,
};

// Map a controller/vendor description string to a PadKind.
inline PadKind pad_kind(std::string_view name) noexcept {
    auto contains_icase = [name](std::string_view needle) noexcept -> bool {
        if (needle.empty() || needle.size() > name.size()) {
            return false;
        }
        for (size_t i = 0; i + needle.size() <= name.size(); ++i) {
            bool match = true;
            for (size_t j = 0; j < needle.size(); ++j) {
                const unsigned char a = static_cast<unsigned char>(name[i + j]);
                const unsigned char b = static_cast<unsigned char>(needle[j]);
                if (std::tolower(a) != std::tolower(b)) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return true;
            }
        }
        return false;
    };

    if (contains_icase("dualsense") || contains_icase("dualshock") ||
        contains_icase("playstation") || contains_icase("sony") ||
        contains_icase("ps4") || contains_icase("ps5")) {
        return PadKind::PlayStation;
    }
    if (contains_icase("nintendo") || contains_icase("switch") ||
        contains_icase("joy-con") || contains_icase("joycon") ||
        contains_icase("pro controller")) {
        return PadKind::Nintendo;
    }
    if (contains_icase("xbox") || contains_icase("xinput") ||
        contains_icase("microsoft") || contains_icase("steam deck")) {
        return PadKind::Xbox;
    }
    return PadKind::Generic;
}

// Logical player-facing control action.
enum class Control : uint8_t {
    Confirm = 0,
    Cancel = 1,
    Action = 2,
    Menu = 3,
    L1 = 4,
    R1 = 5,
    L2 = 6,
    R2 = 7,
    L3 = 8,
    R3 = 9,
    Options = 10,
    Share = 11,
};

// Geographical diamond button position (independent of vendor printed labels).
enum class SourceButton : uint8_t {
    South = 0,
    East = 1,
    West = 2,
    North = 3,
    LeftBumper = 4,
    RightBumper = 5,
    LeftTrigger = 6,
    RightTrigger = 7,
    LeftStickClick = 8,
    RightStickClick = 9,
    Start = 10,
    Select = 11,
};

// Resolved prompt glyph string and associated face/shoulder button.
struct PromptGlyph {
    SourceButton button;
    std::string_view label;
};

// Geographical glyph lookup for a SourceButton on a given PadKind.
constexpr PromptGlyph pad_prompt(PadKind kind, SourceButton button) noexcept {
    switch (button) {
    case SourceButton::South:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Cross"};
        case PadKind::Nintendo: return {button, "B"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "A"};
        }
        break;
    case SourceButton::East:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Circle"};
        case PadKind::Nintendo: return {button, "A"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "B"};
        }
        break;
    case SourceButton::West:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Square"};
        case PadKind::Nintendo: return {button, "Y"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "X"};
        }
        break;
    case SourceButton::North:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Triangle"};
        case PadKind::Nintendo: return {button, "X"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "Y"};
        }
        break;
    case SourceButton::LeftBumper:
        switch (kind) {
        case PadKind::PlayStation: return {button, "L1"};
        case PadKind::Nintendo: return {button, "L"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "LB"};
        }
        break;
    case SourceButton::RightBumper:
        switch (kind) {
        case PadKind::PlayStation: return {button, "R1"};
        case PadKind::Nintendo: return {button, "R"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "RB"};
        }
        break;
    case SourceButton::LeftTrigger:
        switch (kind) {
        case PadKind::PlayStation: return {button, "L2"};
        case PadKind::Nintendo: return {button, "ZL"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "LT"};
        }
        break;
    case SourceButton::RightTrigger:
        switch (kind) {
        case PadKind::PlayStation: return {button, "R2"};
        case PadKind::Nintendo: return {button, "ZR"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "RT"};
        }
        break;
    case SourceButton::LeftStickClick:
        return {button, "L3"};
    case SourceButton::RightStickClick:
        return {button, "R3"};
    case SourceButton::Start:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Options"};
        case PadKind::Nintendo: return {button, "+"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "Menu"};
        }
        break;
    case SourceButton::Select:
        switch (kind) {
        case PadKind::PlayStation: return {button, "Share"};
        case PadKind::Nintendo: return {button, "-"};
        case PadKind::Xbox:
        case PadKind::Generic: return {button, "View"};
        }
        break;
    }
    return {button, "?"};
}

// Resolve a logical Control to its geographical SourceButton and glyph label.
constexpr PromptGlyph prompt_for(PadKind kind, Control control) noexcept {
    switch (control) {
    case Control::Confirm: return pad_prompt(kind, SourceButton::South);
    case Control::Cancel: return pad_prompt(kind, SourceButton::East);
    case Control::Action: return pad_prompt(kind, SourceButton::West);
    case Control::Menu: return pad_prompt(kind, SourceButton::North);
    case Control::L1: return pad_prompt(kind, SourceButton::LeftBumper);
    case Control::R1: return pad_prompt(kind, SourceButton::RightBumper);
    case Control::L2: return pad_prompt(kind, SourceButton::LeftTrigger);
    case Control::R2: return pad_prompt(kind, SourceButton::RightTrigger);
    case Control::L3: return pad_prompt(kind, SourceButton::LeftStickClick);
    case Control::R3: return pad_prompt(kind, SourceButton::RightStickClick);
    case Control::Options: return pad_prompt(kind, SourceButton::Start);
    case Control::Share: return pad_prompt(kind, SourceButton::Select);
    }
    return {SourceButton::South, "?"};
}

// Minimal WASD + Arrow + Enter keyboard-to-pad direction/confirm mapper (#84).
struct KeyboardState {
    bool w = false;
    bool a = false;
    bool s = false;
    bool d = false;
    bool up = false;
    bool down = false;
    bool left = false;
    bool right = false;
    bool enter = false;

    constexpr int axis_x() const noexcept {
        const bool pos = d || right;
        const bool neg = a || left;
        return (pos ? 1 : 0) - (neg ? 1 : 0);
    }

    constexpr int axis_y() const noexcept {
        const bool pos = s || down;
        const bool neg = w || up;
        return (pos ? 1 : 0) - (neg ? 1 : 0);
    }

    constexpr bool confirm_pressed() const noexcept {
        return enter;
    }
};

}  // namespace universal
