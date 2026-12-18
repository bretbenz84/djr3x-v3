// battery.cpp — INA226 pack monitor (see battery.h for wiring).
//
// Minimal register-level driver (no library dependency):
//   0x00 config      — set averaging + conversion times, continuous mode
//   0x02 bus voltage — 1.25 mV/LSB, measured at the VBUS pin (up to 36V: covers
//                      the LiFePO4 charger's 14.6V peak with no divider)
//   0x01 shunt volt  — 2.5 uV/LSB (only used when BATT_SHUNT_MICROOHM > 0)
//   0xFE mfr id      — 0x5449 ("TI"), used as the presence probe
//
// Reads are smoothed with an EMA so telemetry doesn't jitter; the LiFePO4 SOC
// interpretation happens on the HOST (intelligence side), not here.

#include <Arduino.h>
#include <Wire.h>
#include <Preferences.h>   // ESP32 NVS — the SOC ledger survives USB power-off
#include "battery.h"
#include "context.h"
#include "pins.h"
#include "proto_io.h"      // emit_log — gauge anchor/restore diagnostics

#ifndef BATT_INA226_ADDR
#define BATT_INA226_ADDR 0x40      // A0/A1 to GND (module default)
#endif
#ifndef BATT_SHUNT_MICROOHM
#define BATT_SHUNT_MICROOHM 0      // 0 = voltage-only (stock 100 mOhm module
                                   // shunt maxes at +/-0.8A — not motor-ranged)
#endif
#ifndef BATT_CURRENT_SIGN
#define BATT_CURRENT_SIGN 1        // +1 if IN+ faces the battery; -1 if it faces
                                   // the load (calib.h sets the as-built value)
#endif

static bool  s_present = false;
static float s_mv_ema  = -1.0f;
static float s_ma_ema  = 0.0f;

// ---- SOC gauge state (see calib.h "Battery gauge") ----
static Preferences s_prefs;               // NVS namespace "batt", key "mah"
static float    s_soc_mah       = -1.0f;  // remaining mAh; -1 = not initialized yet
static float    s_saved_mah     = -1.0f;  // last value persisted to NVS
static uint32_t s_saved_at_ms   = 0;
static int      s_quiet_ticks   = 0;      // consecutive 1 Hz ticks at rest
static bool     s_full_anchored = false;  // full-anchor fired since last discharge dip
static uint32_t s_last_tick_ms  = 0;      // for the Ah integration dt
static volatile bool s_mark_full_req = false;  // "batt_full" flag: set on the serial
                                               // task, consumed by battery_tick
static volatile bool  s_set_soc_req = false;   // "batt_soc" flag (same handoff)
static volatile float s_set_soc_pct = -1.0f;   // 0..100, valid while s_set_soc_req
static bool s_charging = false;    // debounced on-charger state (calib.h knobs)
// Wall time prevents a delayed sensor task catching up in a burst from
// counting the same few milliseconds as a sustained discharge.
struct Evidence {
  bool active = false;
  uint32_t since = 0;
  bool held(bool valid, uint32_t now, uint32_t duration) {
    if (!active) since = now;
    active = valid;
    return active && now - since >= duration;
  }
};
static Evidence s_enter, s_discharge, s_strong;
static uint32_t s_last_sample_ms = 0;
static void reset_evidence() {
  s_enter.active = s_discharge.active = s_strong.active = false;
}
// Turn since plugged in (context.h charger_wind_deg): zeroed on both charger edges and
// kept in NVS ("cwind") so a reboot on the charger (a USB serial open resets this board)
// still knows how far the cord is wound. Saved only at rest and after 2° of change.
static float s_wind_saved = 0.0f;
static bool  s_wind_reset = false;
static const float WIND_SAVE_DEG = 2.0f;
static volatile bool s_chg_assert_req = false;  // "chg_assert" flag (same handoff
static volatile bool s_chg_assert_on  = false;  // as batt_full/batt_soc)

static const uint16_t REG_CONFIG = 0x00;
static const uint16_t REG_SHUNT  = 0x01;
static const uint16_t REG_BUS    = 0x02;
static const uint16_t REG_MFR_ID = 0xFE;

static bool ina_write16(uint8_t reg, uint16_t val) {
  Wire.beginTransmission(BATT_INA226_ADDR);
  Wire.write(reg);
  Wire.write((uint8_t)(val >> 8));
  Wire.write((uint8_t)(val & 0xFF));
  return Wire.endTransmission() == 0;
}

static bool ina_read16(uint8_t reg, uint16_t &out) {
  Wire.beginTransmission(BATT_INA226_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)BATT_INA226_ADDR, 2) != 2) return false;
  out = ((uint16_t)Wire.read() << 8) | Wire.read();
  return true;
}

void battery_init() {
#if BATT_SHUNT_MICROOHM > 0
  // Restore the SOC ledger from NVS. Boot-time voltage reconciliation (full
  // anchor / knee clamps / plateau fallback) happens in battery_tick once the
  // first valid quiet readings arrive — VBUS needs a moment to be sampled.
  s_prefs.begin("batt", false);
  s_soc_mah = s_prefs.getFloat("mah", -1.0f);
  s_saved_mah = s_soc_mah;
  if (s_soc_mah >= 0.0f) {
    char buf[64];
    snprintf(buf, sizeof(buf), "battery: SOC ledger restored (%.0f mAh, %.0f%%)",
             s_soc_mah, 100.0f * s_soc_mah / (float)BATT_CAPACITY_MAH);
    emit_log("info", buf);
  }
  // Restore the charging latch — it must survive a reboot (USB serial opens
  // reset this board on the host Mac). A full pack on a tapered/finished
  // charger presents ~0 mA and sub-14V at the pack node (bad ~160 mΩ junction),
  // so a rebooted board could NOT re-detect the cable and released the drive
  // while plugged in. Restoring the latch keeps drive locked; a genuine unplug
  // still releases via the sustained-discharge exit proof.
  s_charging = s_prefs.getBool("chg", false);
  if (s_charging) {
    emit_log("info", "battery: charging latch restored - drive stays locked");
    s_wind_saved = s_prefs.getFloat("cwind", 0.0f);
    LOCK_STATE();
    g_ctx.charging = true;
    g_ctx.charger_wind_deg = s_wind_saved;
    UNLOCK_STATE();
  }
#endif
  // A failed boot probe must not erase a persisted travel lock.
  uint16_t mfr = 0;
  s_present = ina_read16(REG_MFR_ID, mfr) && mfr == 0x5449;
  if (!s_present) {
    Serial.println("{\"v\":1,\"type\":\"log\",\"msg\":\"battery: no INA226 at 0x40 — batt_mv=-1 (unknown)\"}");
    return;
  }
  // AVG=16 samples, 1.1ms conversions, shunt+bus continuous: ~35ms per averaged
  // result — far faster than the 10 Hz tick, so every read is fresh.
  ina_write16(REG_CONFIG, 0x4527);
  Serial.println("{\"v\":1,\"type\":\"log\",\"msg\":\"battery: INA226 online (pack voltage sense)\"}");
}

#if BATT_SHUNT_MICROOHM > 0
// Persist the ledger when it moved enough or enough time passed (NVS wear-safe:
// worst case ~6 writes/hour; the partition wear-levels far beyond that).
static void soc_maybe_save(uint32_t now) {
  if (s_soc_mah < 0.0f) return;
  const bool moved = fabsf(s_soc_mah - s_saved_mah) >= (float)BATT_SOC_SAVE_DELTA_MAH;
  const bool due   = (uint32_t)(now - s_saved_at_ms) >= (uint32_t)BATT_SOC_SAVE_SECS * 1000u;
  if (!moved && !due) return;
  s_prefs.putFloat("mah", s_soc_mah);
  s_saved_mah = s_soc_mah;
  s_saved_at_ms = now;
}

// Coarse plateau estimate for a first boot with no ledger (rest voltage, 4S LiFePO4).
static float soc_from_rest_mv(float mv) {
  if (mv >= BATT_SOC_FULL_ANCHOR_MV) return 1.00f;
  if (mv >= 13150.0f) return 0.70f;
  if (mv >= 13000.0f) return 0.40f;
  if (mv >= (float)BATT_SOC_KNEE1_MV) return 0.25f;
  if (mv >= (float)BATT_SOC_KNEE2_MV) return 0.12f;
  return 0.05f;
}
#endif

bool battery_present() { return s_present; }

bool battery_gauge_available() {
#if BATT_SHUNT_MICROOHM > 0
  return s_present;
#else
  return false;
#endif
}

void battery_request_mark_full() { s_mark_full_req = true; }

void battery_request_charge_assert(bool on) {
  LOCK_STATE();
  s_chg_assert_on = on;      // value BEFORE arming (same ordering as batt_soc)
  s_chg_assert_req = true;
  UNLOCK_STATE();
}

void battery_request_set_soc(float pct) {
  if (pct < 0.0f) pct = 0.0f;
  if (pct > 100.0f) pct = 100.0f;
  s_set_soc_pct = pct;      // write the value BEFORE arming, so battery_tick can
  s_set_soc_req = true;     // never observe the flag with a stale percentage
}

#if BATT_SHUNT_MICROOHM > 0
static void update_gauge(uint32_t now, bool have_mv) {
  const float dt_h = (s_last_tick_ms == 0) ? 0.0f
                     : (float)(uint32_t)(now - s_last_tick_ms) / 3600000.0f;
  s_last_tick_ms = now;

  // Rest tracking: idle-electronics draw only. Any INFLOW disqualifies rest
  // outright — the charger DOES cross the shunt in the current wiring (the old
  // "charge current never crosses the shunt" note is stale), and during its
  // ramp/taper the current dips under the quiet bar while the terminals sit at
  // SUPPLY voltage: 20 such ticks anchored a 22% pack to "100%" (field
  // 2026-07-17, plug-in event 00:31). Charging is handled by coulomb counting
  // + the taper-time batt_full mark, never by voltage anchors.
  const bool inflow = (s_ma_ema < -(float)BATT_CHARGE_DETECT_MA) || s_charging;
  const bool quiet = !inflow && fabsf(s_ma_ema) < (float)BATT_SOC_QUIET_MA;
  s_quiet_ticks = quiet ? s_quiet_ticks + 1 : 0;

  // Rest-voltage ESTIMATE for the anchors: back out the IR sag of the idle draw
  // (~160 mΩ junction: even 1.3 A hides 0.2 V). Only meaningful when quiet.
  const float rest_mv = s_mv_ema + s_ma_ema * (float)BATT_PACK_IR_MOHM / 1000.0f;

  // Host-commanded full mark (batt_full): the operator watched the charger's
  // taper current hit cutoff, which is BETTER evidence than our rest-voltage
  // anchor (it works mid-absorption, when current still flows and the pack
  // never looks "quiet"). Outranks the ledger like the boot anchor; persisted
  // immediately so a power-off right after the click can't lose it. Also
  // initializes a ledger that never existed (s_soc_mah == -1).
  if (s_mark_full_req) {
    s_mark_full_req = false;
    s_soc_mah = (float)BATT_CAPACITY_MAH;
    s_full_anchored = true;   // same once-per-charge arming as the rest anchor
    s_prefs.putFloat("mah", s_soc_mah);
    s_saved_mah = s_soc_mah;
    s_saved_at_ms = now;
    emit_log("info", "battery: host marked pack full - SOC set to 100%");
  }

  // Host-commanded arbitrary SOC (batt_soc): the operator KNOWS the real level —
  // e.g. correcting an accidental mark-full. Outranks the ledger exactly like the
  // full mark, and is persisted immediately for the same reason.
  if (s_set_soc_req) {
    s_set_soc_req = false;
    const float pct = s_set_soc_pct;
    s_soc_mah = (pct / 100.0f) * (float)BATT_CAPACITY_MAH;
    // Only a genuine 100% should leave the full anchor armed; anything less must
    // re-arm it so a later real charge can still anchor at the top.
    s_full_anchored = (pct >= 100.0f);
    s_prefs.putFloat("mah", s_soc_mah);
    s_saved_mah = s_soc_mah;
    s_saved_at_ms = now;
    char buf[64];
    snprintf(buf, sizeof(buf), "battery: host set SOC to %.0f%%", pct);
    emit_log("info", buf);
  }

  if (s_soc_mah < 0.0f && have_mv && s_quiet_ticks >= BATT_SOC_ANCHOR_TICKS) {
    // First boot ever (no ledger): coarse init from the rest voltage.
    s_soc_mah = soc_from_rest_mv(rest_mv) * (float)BATT_CAPACITY_MAH;
    emit_log("info", "battery: SOC initialized from rest voltage (no ledger)");
  }

  if (s_soc_mah >= 0.0f) {
    // Coulomb count: + ma = discharging (sign handled above). Charging through
    // the shunt (if ever wired that way) counts back in for free.
    s_soc_mah -= s_ma_ema * dt_h;
    s_soc_mah = clampf(s_soc_mah, 0.0f, (float)BATT_CAPACITY_MAH);

    if (have_mv && s_quiet_ticks >= BATT_SOC_ANCHOR_TICKS) {
      // FULL anchor: rest voltage at/above the anchor = the pack was charged
      // while we were dark -> 100%. Once per charge (rearms after a real dip).
      if (rest_mv >= (float)BATT_SOC_FULL_ANCHOR_MV && !s_full_anchored) {
        s_soc_mah = (float)BATT_CAPACITY_MAH;
        s_full_anchored = true;
        emit_log("info", "battery: rest voltage at full anchor - SOC reset to 100%");
      } else if (rest_mv < (float)BATT_SOC_FULL_ANCHOR_MV - 100.0f) {
        s_full_anchored = false;
      }
      // KNEE clamps: the sharp end of the LiFePO4 curve outranks the ledger —
      // clamp DOWN only (never up: a sagging ledger must not be inflated).
      const float knee1 = (float)BATT_CAPACITY_MAH * BATT_SOC_KNEE1_PCT / 100.0f;
      const float knee2 = (float)BATT_CAPACITY_MAH * BATT_SOC_KNEE2_PCT / 100.0f;
      if (rest_mv < (float)BATT_SOC_KNEE2_MV && s_soc_mah > knee2) {
        s_soc_mah = knee2;
        emit_log("warn", "battery: rest voltage below low knee - SOC clamped (pack is LOW)");
      } else if (rest_mv < (float)BATT_SOC_KNEE1_MV && s_soc_mah > knee1) {
        s_soc_mah = knee1;
        emit_log("info", "battery: rest voltage below knee - SOC clamped");
      }
    }
    soc_maybe_save(now);
  }
}
#endif

void battery_tick(bool gauge_tick) {
  if (!s_present) return;

  // INA226 Mask/Enable bit 3 clears on read. Never use a stale conversion
  // to unlock, including for the operator shortcut.
  uint16_t flags = 0;
  const bool fresh = ina_read16(0x06, flags) && (flags & 0x08);
  // Voltage and current are INDEPENDENT measurements (VBUS pin vs the IN+/IN-
  // shunt path) — a build can have either wired without the other, so an
  // unwired VBUS must not block the current read (it used to early-return here).
  bool have_mv = false;
  float current_mv = -1.0f;
  uint16_t raw = 0;
  if (ina_read16(REG_BUS, raw)) {          // transient bus error: keep last EMA
    float mv = raw * 1.25f;
    if (mv >= 1000.0f) {                   // VBUS unwired/floating — don't report garbage
      current_mv = mv;
      if (gauge_tick) s_mv_ema = (s_mv_ema < 0.0f) ? mv : (0.8f * s_mv_ema + 0.2f * mv);
      have_mv = true;
    }
  }

#if BATT_SHUNT_MICROOHM > 0
  bool have_ma = false;
  float current_ma = 0.0f;
  uint16_t sraw = 0;
  if (ina_read16(REG_SHUNT, sraw)) {
    // 2.5 uV/LSB across the shunt; I = V/R. Signed register; BATT_CURRENT_SIGN
    // maps the as-built sense orientation onto "+ = discharging" (§6.1).
    float uv = (int16_t)sraw * 2.5f;
    float ma = (float)BATT_CURRENT_SIGN * uv * 1000.0f / (float)BATT_SHUNT_MICROOHM;
    current_ma = ma;
    have_ma = true;
    if (gauge_tick) s_ma_ema = 0.8f * s_ma_ema + 0.2f * ma;
  }

  // ---- SOC gauge (1 Hz tick) ----
  const uint32_t now = millis();
  if (gauge_tick) update_gauge(now, have_mv);

  // Host-asserted charging state (chg_assert): the OPERATOR says the cable is
  // on/off — the escape hatch for the states this gauge cannot see (a finished
  // supply at ~0 mA on a full pack is electrically identical to unplugged;
  // field 2026-08-07, the flinch-on-the-cord rollback). Locking is always
  // accepted. Unlocking is sanity-checked: with definite charge current
  // flowing in, the cable is demonstrably attached and the word is refused.
  LOCK_STATE();
  const bool charge_assert_req = s_chg_assert_req;
  const bool want = s_chg_assert_on;
  s_chg_assert_req = false;
  const bool wheels_idle = !g_ctx.wheels.dl && !g_ctx.wheels.dr &&
      fabsf(g_ctx.odom.ang) < 0.02f && fabsf(g_ctx.odom.lin) < 0.01f;
  UNLOCK_STATE();
  if (now - s_last_sample_ms > BATT_CHARGE_MAX_GAP_MS) reset_evidence();
  s_last_sample_ms = now;
  if (charge_assert_req) {
    if (want != s_charging) {
      // Use this tick's readings: the display EMA retains pre-unplug charging
      // current for seconds. Missing readings must never validate an unlock.
      if (!want && (!fresh || !have_ma || !have_mv || !wheels_idle ||
                    current_ma < 0.0f ||
                    current_mv >= (float)BATT_CHARGE_DETECT_MV)) {
        emit_log("warn", "battery: unplug assertion refused - charger evidence "
                         "or moving/missing sample; keeping drive locked");
      } else {
        s_charging = want;
        if (!want) {
          // Retire pre-unplug history so automatic detection cannot re-latch
          // from the old charger's smoothed voltage/current on following ticks.
          s_mv_ema = current_mv;
          s_ma_ema = current_ma;
        }
        reset_evidence();
        s_wind_reset = true;
        s_prefs.putBool("chg", s_charging);
        emit_event_kv("charging", "state", s_charging ? "on" : "off");
        emit_log("info", s_charging
                 ? "battery: host asserted on-charger - drive locked out"
                 : "battery: host asserted unplugged - drive released");
      }
    }
  }

  // Charge flow or charger voltage can independently lock. Release requires
  // both readings, no wheel load and continuous net discharge. Even one
  // near-zero or inflow sample cancels both release timers.
  const bool high = have_mv && current_mv >= BATT_CHARGE_DETECT_MV;
  const bool inflow = have_ma && current_ma <= -BATT_CHARGE_DETECT_MA;
  const bool discharge = s_charging && fresh && wheels_idle && have_mv && !high &&
      have_ma && current_ma >= BATT_CHARGE_EXIT_DISCHARGE_MA;
  const bool enter = s_enter.held(!s_charging && (high || inflow), now, BATT_CHARGE_ENTER_MS);
  const bool sustained = s_discharge.held(discharge, now, BATT_CHARGE_MARGINAL_MS);
  const bool strong = s_strong.held(discharge && current_ma >= BATT_CHARGE_STRONG_MA,
                                    now, BATT_CHARGE_STRONG_MS);
  if (enter || sustained || strong) {
    s_charging = enter;
    if (!enter) {
      s_mv_ema = current_mv;
      s_ma_ema = current_ma;
    }
    reset_evidence();
    s_wind_reset = true;
    s_prefs.putBool("chg", s_charging);
    emit_event_kv("charging", "state", s_charging ? "on" : "off");
    char buf[128];
    snprintf(buf, sizeof(buf), "battery: %s (raw %.0f mV, %.0f mA, %s)",
             enter ? "charger detected - drive locked out" : "charger disconnected - drive released",
             current_mv, have_ma ? current_ma : NAN,
             enter ? (inflow ? "inflow" : "voltage") : (strong ? "strong" : "sustained"));
    emit_log("info", buf);
  }
#endif

  LOCK_STATE();
  if (have_mv && s_mv_ema >= 0) g_ctx.batt_mv = (int16_t)(s_mv_ema + 0.5f);
#if BATT_SHUNT_MICROOHM > 0
  g_ctx.batt_ma = (int16_t)s_ma_ema;
  g_ctx.charging = s_charging;
  g_ctx.batt_soc = (s_soc_mah >= 0.0f)
      ? (int8_t)(100.0f * s_soc_mah / (float)BATT_CAPACITY_MAH + 0.5f) : (int8_t)-1;
  const bool wind_reset = s_wind_reset;
  if (wind_reset) g_ctx.charger_wind_deg = 0.0f;
  const float wind = g_ctx.charger_wind_deg;
  const bool wind_at_rest = fabsf(g_ctx.odom.ang) < 0.02f;
#endif
  UNLOCK_STATE();
#if BATT_SHUNT_MICROOHM > 0
  if (wind_reset) {
    s_wind_reset = false;
    s_wind_saved = 0.0f;
    s_prefs.putFloat("cwind", 0.0f);
  } else if (gauge_tick && s_charging && wind_at_rest && fabsf(wind - s_wind_saved) >= WIND_SAVE_DEG) {
    s_wind_saved = wind;
    s_prefs.putFloat("cwind", wind);
  }
#endif
}
