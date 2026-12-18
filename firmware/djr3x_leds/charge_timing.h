#pragma once
#include <FastLED.h>

// FastLED 3.10.3 on ESP32 starts each RMT transfer asynchronously. At 800 kbit/s
// even the longer strip (98 pixels) takes about 3 ms plus reset. Allow 5 ms
// including millis() rounding. Only the main loop touches this shared clock.
namespace chargeTiming {
constexpr uint32_t FRAME_MS = 40;
constexpr uint32_t GAP_MS = 5;

struct Clock {
    uint32_t chestAt = 0;
    uint32_t meterAt = 0;
    bool meterSent = false;

    bool chestDueAllowed() const {
        if (!meterSent) return true;
        const uint32_t age = millis() - meterAt;
        // Reserve time on both sides of the next mouth frame. The reservation
        // expires by itself when the head leaves charge mode.
        return age >= GAP_MS && (age < FRAME_MS - GAP_MS || age > FRAME_MS);
    }
};

inline Clock &clock() {
    static Clock shared;
    return shared;
}
}
