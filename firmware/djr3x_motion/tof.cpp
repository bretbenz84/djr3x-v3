// tof.cpp — ToF (Time-of-Flight) distance subsystem: 8 radial sensors.
//
// Layout (docs/motion_protocol.md §6): mounted at the 540 mm base-ring surface, every
// 45° starting 22.5° off the forward axis (no sensor on the cardinals themselves):
//   - 2× LONG  VL53L1X FRONT pair (fl / fr, ±22.5° off forward)  — wall sense + stop reflex
//   - 2× LONG  VL53L1X REAR  pair (rl / rr, ±22.5° off rearward) — reversing reflex
//   - 2× SHORT VL53L0X LEFT  pair (lf / lb, ±22.5° off left)     — lateral clearance
//   - 2× SHORT VL53L0X RIGHT pair (rf / rb, ±22.5° off right)    — lateral clearance
// The long pairs give room-scale range fore/aft; the short pairs read the hallway
// wall distance for the manual steering assist (control.cpp).
//
// Owns hal_read_tof() / hal_tof_init() for ALL builds, gated by MOTION_TOF_PRESENT
// (hal.h) independently of the motor drivers — the base can drive on real motors +
// encoders while the ToF sensors are still unwired. Until they are wired, the stub
// reports a clear room (obstacle avoidance inactive); safety.cpp's zone reflex runs
// against whatever this returns.
//
// ⚠ SCAFFOLD — validate on hardware. The addressing sequence, timing budgets, and the
//   sensor→field mapping all need a bench check. Bring-up aid: hal_tof_init() emits one
//   `log` line per sensor (OK/FAIL) + a tally over the wire, so wiring the bus is
//   observable in the serial monitor / Mac logs ([motion_fw] tof[…]) not silent.
//
// Addressing: TCA9548A I²C mux ONLY. All 8 sensors keep the default 0x29 and the mux
// selects one channel at a time (zero XSHUT GPIOs). 8 sensors exceed the ESP32's free
// GPIOs for XSHUT sequencing, so that scheme is unsupported for this layout (#error).
//
// FRONT MATRIX OVERLAY (MOTION_TOF_MATRIX_PRESENT, tof_matrix.cpp): the DFRobot 8x8
// Matrix ToF at the direct front contributes floor-rejected left/right-half obstacle
// distances that override (radial absent) or min-combine into (radial present) the
// front pair fl/fr at the end of hal_read_tof — the zone reflex sees ONE front pair
// either way. An optional REAR matrix (same bus, facing back) folds into rl/rr the
// same way; side fields are untouched.
#include "hal.h"            // MOTION_TOF_PRESENT / _TOF_MATRIX_PRESENT / _TOF_USE_MUX + TofMm
#include "tof_matrix.h"     // front 8x8 matrix (no-op stubs when not built in)

#if MOTION_TOF_MATRIX_PRESENT
// Conservative pair combine (front or rear) for a radial reading and its matrix
// half: nearest valid wins; -1 only when both are errored/absent.
static inline int16_t tof_matrix_combine(int16_t radial, int16_t matrix) {
  if (radial < 0) return matrix;
  if (matrix < 0) return radial;
  return (radial < matrix) ? radial : matrix;
}
#endif

#if MOTION_TOF_PRESENT
#include "pins.h"
#include "calib.h"
#include "tof_filter.h"
#include "tof_xtalk.h"
#include "tof_silent.h"
#include "proto_io.h"       // emit_log — per-sensor bring-up diagnostics
#include "i2c_trunk.h"
#include <Arduino.h>
#include <Wire.h>
#include <new>
#include <VL53L0X.h>        // Pololu vl53l0x-arduino (short-range diagonals)
#include <VL53L1X.h>        // Pololu vl53l1x-arduino (long-range cardinals)

#if !MOTION_TOF_USE_MUX
#error "The 8-sensor ToF layout (4x VL53L0X + 4x VL53L1X) requires the TCA9548A mux: \
8 sensors exceed the ESP32's free XSHUT GPIOs. Build with -DMOTION_TOF_USE_MUX=1 (default)."
#endif

// Index order == read order == TofMm field order. First TOF_SHORT_COUNT are the
// short VL53L0X (mux 0..3); the rest are the long VL53L1X (mux 4..7). The mux channel
// for index i is simply i. EDIT THIS TABLE (and hal_read_tof below) to match wiring.
//   idx mux type     field  placement (screen bearing; front = up = 90°, CCW+)
//   0   0   VL53L0X  lf     left-front   (157.5°)
//   1   1   VL53L0X  lb     left-back    (202.5°)
//   2   2   VL53L0X  rf     right-front  ( 22.5°)
//   3   3   VL53L0X  rb     right-back   (337.5°)
//   4   4   VL53L1X  fl     front-left   (112.5°)
//   5   5   VL53L1X  fr     front-right  ( 67.5°)
//   6   6   VL53L1X  rl     rear-left    (247.5°)
//   7   7   VL53L1X  rr     rear-right   (292.5°)
static const char* const TOF_LABEL[TOF_COUNT] = {
  "lf", "lb", "rf", "rb", "fl", "fr", "rl", "rr",
};

static VL53L0X s_short[TOF_SHORT_COUNT];   // index i in [0, TOF_SHORT_COUNT)
static VL53L1X s_long[TOF_LONG_COUNT];     // index i - TOF_SHORT_COUNT in [0, TOF_LONG_COUNT)
static bool    s_ok[TOF_COUNT] = {false};  // did this sensor init? gates reads (skip dead ones)

// Latest distance per sensor (persists across calls). hal_read_tof reads ONE sensor
// per call (round-robin) so a blocking continuous read never stalls the loop; the rest
// keep their last value. -1 = error / not present.
static int16_t s_dist[TOF_COUNT] = { -1, -1, -1, -1, -1, -1, -1, -1 };
static uint8_t s_err_streak[TOF_COUNT] = {0};   // consecutive failed reads per sensor
static TofSilent s_silent[TOF_COUNT];           // a sensor that stopped answering is asked less often
static bool    s_answered = false;              // did the last read_mm get any answer from its sensor?
static int     s_next = 0;                  // round-robin cursor
// Raw diagnostics for the two front radials (index 4 = fl, 5 = fr): what the sensor
// itself reported before any host-side filtering. Emitted only under tof_debug.
struct TofRawDiag { int raw_mm = -1, status = -1, input_mm = -1; float sig = -1.f, amb = -1.f, spads = -1.f; };
static TofRawDiag s_diag[2];
static inline int diag_slot(int i) { return i == 4 ? 0 : (i == 5 ? 1 : -1); }

// Per-sensor filter (tof_filter.h): fast-attack / slow-release + big-drop
// confirmation, so a single-frame phantom near return can't flap the reflex.
static TofFilt s_filt[TOF_COUNT];

static inline uint8_t mux_ch(int i) { return (uint8_t)i; }   // sensor index -> mux channel

// Select a mux channel; returns false if the mux did not ACK (so we don't trust a read
// of a possibly-still-old channel).
static bool mux_select(uint8_t ch) {
  Wire.beginTransmission(TOF_MUX_ADDR);
  Wire.write(1 << ch);
  return Wire.endTransmission() == 0;
}

// Final "N/8 up" tally after init — warn (not info) if any sensor is missing so a
// half-wired bus is obvious at a glance.
static void tof_report_tally() {
  int up = 0;
  for (int i = 0; i < TOF_COUNT; i++) up += s_ok[i] ? 1 : 0;
  char buf[48];
  snprintf(buf, sizeof(buf), "tof: %d/%d sensors up", up, TOF_COUNT);
  emit_log(up == TOF_COUNT ? "info" : "warn", buf);
}

// One setup path for boot and repair. Never configure the previous branch on mux failure.
static bool start_sensor(int i, bool restart) {
  if (!mux_select(mux_ch(i))) return false;
  if (i < TOF_SHORT_COUNT) {
    VL53L0X& sensor = s_short[i];
    if (restart) {
      sensor.stopContinuous();
      new (&sensor) VL53L0X();  // reset driver state in its existing static storage
    }
    sensor.setTimeout(TOF_TIMEOUT_MS);
    if (!sensor.init() || !sensor.setMeasurementTimingBudget(TOF_L0X_TIMING_BUDGET_US)) return false;
    sensor.startContinuous();
    return sensor.last_status == 0;
  }
  const int j = i - TOF_SHORT_COUNT;
  VL53L1X& sensor = s_long[j];
  if (restart) new (&sensor) VL53L1X();  // discard cached calibration and timeout state; init performs a soft reset
  sensor.setTimeout(TOF_TIMEOUT_MS);
  // Pololu init checks the model BEFORE it pulses SOFT_RESET. A wedged module can
  // ACK 0x29 but fail that check forever. On these dedicated L1X mux branches only,
  // pulse reset first if identification fails. init must still verify the model.
  if (restart) {
    const uint16_t id = sensor.readReg16Bit(VL53L1X::IDENTIFICATION__MODEL_ID);
    if (id != 0xEACC || sensor.last_status != 0) {
      sensor.writeReg(VL53L1X::SOFT_RESET, 0);
      delayMicroseconds(100);
      sensor.writeReg(VL53L1X::SOFT_RESET, 1);
      delay(2);
      const uint16_t after = sensor.readReg16Bit(VL53L1X::IDENTIFICATION__MODEL_ID);
      char msg[88];
      snprintf(msg, sizeof(msg), "tof[%d] %s: soft reset, model %04X -> %04X, rc=%u",
               i, TOF_LABEL[i], (unsigned)id, (unsigned)after, (unsigned)sensor.last_status);
      emit_log("warn", msg);
    }
  }
  if (!sensor.init() || !sensor.setDistanceMode(VL53L1X::Long) ||
      !sensor.setMeasurementTimingBudget(TOF_L1X_TIMING_BUDGET_US)) return false;
  // Crosstalk compensation for a channel whose lens returns light on its own
  // (calib.h TOF_L1X_XTALK_KCPS_PER_SPAD); written before ranging starts.
  static const float kXtalk[TOF_LONG_COUNT] = TOF_L1X_XTALK_KCPS_PER_SPAD;
  if (kXtalk[j] > 0.f) {
    sensor.writeReg16Bit(VL53L1X::ALGO__CROSSTALK_COMPENSATION_PLANE_OFFSET_KCPS, tof_xtalk_plane_offset_reg(kXtalk[j]));
    sensor.writeReg16Bit(VL53L1X::ALGO__CROSSTALK_COMPENSATION_X_PLANE_GRADIENT_KCPS, 0);
    sensor.writeReg16Bit(VL53L1X::ALGO__CROSSTALK_COMPENSATION_Y_PLANE_GRADIENT_KCPS, 0);
    sensor.writeReg16Bit(VL53L1X::ALGO__RANGE_IGNORE_THRESHOLD_MCPS, tof_range_ignore_reg(kXtalk[j], TOF_L1X_XTALK_RIT_MULT));
    char xb[80];
    snprintf(xb, sizeof(xb), "tof[%d] %s: xtalk %.0f kcps/SPAD, ignore near targets under %.0f",
             i, TOF_LABEL[i], (double)kXtalk[j], (double)(kXtalk[j] * TOF_L1X_XTALK_RIT_MULT));
    emit_log("info", xb);
  }
  sensor.startContinuous(TOF_L1X_INTERMEASUREMENT_MS);
  return sensor.last_status == 0;
}

void hal_tof_init() {
  // Wire lifecycle, 100 kHz clock, and bounded timeout are owned centrally by
  // i2c_trunk. No client may re-begin or silently retune the shared controller.

  // Probe the mux first: if it doesn't ACK, every sensor below will "fail" — say so
  // once, pointing at the real culprit (mux address / SDA-SCL / power) not 8 sensors.
  Wire.beginTransmission(TOF_MUX_ADDR);
  if (Wire.endTransmission() != 0) {
    char buf[64];
    snprintf(buf, sizeof(buf), "tof: TCA9548A mux not found at 0x%02X", TOF_MUX_ADDR);
    emit_log("error", buf);
  }

  for (int i = 0; i < TOF_COUNT; ++i) {
    s_ok[i] = start_sensor(i, false);
    if (!s_ok[i]) {
      s_silent[i].misses = TOF_ERR_STREAK_STALE;
      s_silent[i].retry_at = millis() + TOF_SILENT_RETRY_MS + i * 137u;
    }
    char buf[72];
    snprintf(buf, sizeof(buf), "tof[%d] %-5s ch%u %s: %s", i, TOF_LABEL[i], mux_ch(i),
             i < TOF_SHORT_COUNT ? "VL53L0X" : "VL53L1X", s_ok[i] ? "OK" : "FAIL");
    emit_log(s_ok[i] ? "info" : "warn", buf);
  }

  tof_report_tally();

#if MOTION_TOF_MATRIX_PRESENT
  tof_matrix_init();        // deferred background init (~5 s settle off this path)
#endif
}

// Is this sensor on the bus at all? One address probe behind its mux channel (well under a
// millisecond), so retrying a sensor that is unplugged does not cost a TOF_TIMEOUT_MS wait.
static bool tof_on_bus(int i) {
  if (!mux_select(mux_ch(i))) return false;
  Wire.beginTransmission(i < TOF_SHORT_COUNT ? s_short[i].getAddress()
                                             : s_long[i - TOF_SHORT_COUNT].getAddress());
  return Wire.endTransmission() == 0;
}

// Read one sensor by index. Returns mm, or -1 on a genuine read error / no comms.
// A value at/over the per-type out-of-range cap means "nothing in range = clear".
// s_answered says whether the sensor gave any result at all (a doubtful range is an answer).
static int read_mm(int i) {
  const int d = diag_slot(i);
  if (d >= 0) s_diag[d] = TofRawDiag();
  s_answered = false;
  if (!s_ok[i]) return -1;                        // dead sensor: skip the blocking I²C wait
  if (!mux_select(mux_ch(i))) return -1;           // mux NACK: channel didn't switch — don't trust it

  if (i < TOF_SHORT_COUNT) {                       // VL53L0X
    const int mm = s_short[i].readRangeContinuousMillimeters();
    if (s_short[i].timeoutOccurred() || s_short[i].last_status != 0) return -1;
    s_answered = true;
    if (mm >= TOF_L0X_OUT_OF_RANGE_MM) return TOF_L0X_OUT_OF_RANGE_MM;
    return mm;
  }

  VL53L1X& s = s_long[i - TOF_SHORT_COUNT];        // VL53L1X
  const int mm = (int)s.read();                    // blocking read of the continuous result
  if (s.timeoutOccurred() || s.last_status != 0) return -1;
  if (d >= 0) {
    s_diag[d].raw_mm = mm; s_diag[d].status = (int)s.ranging_data.range_status;
    s_diag[d].sig = s.ranging_data.peak_signal_count_rate_MCPS;
    s_diag[d].amb = s.ranging_data.ambient_count_rate_MCPS;
    if (tof_debug_active())   // one extra register read, diagnostic only (8.8 fixed point)
      s_diag[d].spads = s.readReg16Bit(VL53L1X::RESULT__DSS_ACTUAL_EFFECTIVE_SPADS_SD0) / 256.f;
  }
  s_answered = true;
  // Accept only plain valid + min-range-clipped. RangeValidNoWrapCheckFail is
  // REJECTED (treated as out-of-range): field data 2026-07-21 showed it is the
  // wrap-around phantom status — sensors staring into open space aliased far/no
  // returns into random near distances (fl/fr/rr sawtoothed 4 m -> 1 m in an
  // empty room, while rl with a real 1.9 m wall sat rock steady on RangeValid).
  // A real target passes the wrap check on the very next frame, so the cost is
  // one round-robin revisit (~80 ms) of detection latency.
  const VL53L1X::RangeStatus rs = s.ranging_data.range_status;
  const bool valid = (rs == VL53L1X::RangeValid ||
                      rs == VL53L1X::RangeValidMinRangeClipped);
  // Every other status (nothing in range, a failed wrap check, a return too weak or below a
  // compensated channel's own crosstalk) is "nothing in range" for all four long sensors.
  if (!valid || mm >= TOF_L1X_OUT_OF_RANGE_MM) return TOF_L1X_OUT_OF_RANGE_MM;
  return mm;
}

// Only after a failed retry or missed boot. Spread costly setup calls across the shared
// sensor task. Unsigned elapsed time remains valid across millis() rollover.
static void restart_sensor(int i) {
  static uint32_t last[TOF_COUNT] = {};
  static bool attempted[TOF_COUNT] = {};
  static uint32_t last_any = 0;
  const uint32_t now = millis();
  if (now - last_any < 1000u || (attempted[i] && now - last[i] < 30000u)) return;
  if (!tof_restart_allowed()) return;
  s_ok[i] = start_sensor(i, true);
  attempted[i] = true;
  last[i] = last_any = millis();
  // Keep -1 until a sample arrives on the existing staggered retry schedule.
  char buf[80];
  snprintf(buf, sizeof(buf), "tof[%d] %s: reinit %s", i, TOF_LABEL[i],
           s_ok[i] ? "started, waiting for data" : "failed");
  emit_log(s_ok[i] ? "info" : "warn", buf);
}

static void poll_one(int i) {
  // A sensor that stopped answering already publishes -1. It is tried again only every
  // TOF_SILENT_RETRY_MS, and only waited on if it is on the bus (tof_silent.h): asking it
  // every round held up the seven that do answer.
  const uint32_t now = millis();
  const uint32_t offset = (uint32_t)i * 137u;     // spreads retries across rounds
  const bool skip = !tof_silent_ask(s_silent[i], now);
  if (skip || (tof_silent(s_silent[i]) && !tof_on_bus(i))) {
    if (!skip) tof_silent_note(s_silent[i], false, now, offset);
    if (diag_slot(i) >= 0) s_diag[diag_slot(i)] = TofRawDiag();   // nothing was read: no stale raw sample
    return;
  }
  if (!s_ok[i]) {
    restart_sensor(i);
    return;
  }
  const bool retry = tof_silent(s_silent[i]);
  const int mm = read_mm(i);
  if (retry && !s_answered && tof_on_bus(i)) restart_sensor(i);
  if (tof_silent_note(s_silent[i], s_answered, now, offset)) {
    tof_filter_reset(s_filt[i]);                  // its last range is from before it went quiet
    char buf[48];
    snprintf(buf, sizeof(buf), "tof[%d] %s: answering again", i, TOF_LABEL[i]);
    emit_log("info", buf);
  }
  if (diag_slot(i) >= 0) s_diag[diag_slot(i)].input_mm = mm;
  if (mm >= 0) {
    s_err_streak[i] = 0;
    // tof_filter.h: nearer readings attack fast (a big one-frame drop needs a
    // confirming 2nd frame — anti-phantom), farther ones release at a bounded
    // rate. Kills both edge-of-beam strobing and single-frame speckle dips.
    s_dist[i] = tof_filter_step(s_filt[i], (int16_t)mm);
    return;
  }
  // Failed read: hold the last-good value through a TRANSIENT error, but not forever —
  // a sensor that dies while reading "clear" would otherwise freeze that clear distance
  // and silently disable the stop reflex in its direction. After a solid failure streak
  // publish an honest -1 (safety fails open on -1 by documented choice, and the GUI
  // radar/telemetry show the dead sensor instead of a healthy-looking stale distance).
  if (s_err_streak[i] < 255) s_err_streak[i]++;
  if (s_err_streak[i] == TOF_ERR_STREAK_STALE && s_dist[i] != -1) {
    s_dist[i] = -1;
    char buf[72];
    snprintf(buf, sizeof(buf), "tof[%d] %s: %u consecutive read errors - reporting -1",
             i, TOF_LABEL[i], (unsigned)TOF_ERR_STREAK_STALE);
    emit_log("warn", buf);
  } else if (s_err_streak[i] > TOF_ERR_STREAK_STALE) {
    s_dist[i] = -1;                               // stay honest until a read succeeds
  }
}

void hal_read_tof(TofMm& out) {
  // Round-robin, TWO sensors per call (one short + one long) so each sensor refreshes
  // every 4 task ticks (~80 ms at the 50 Hz sensor task) — fresh enough for the stop
  // reflex and the hallway assist at teleop speeds (≤ ~15 mm of travel per revisit).
  // Each continuous sensor produces a sample every ~33-60 ms, so by the time the
  // cursor revisits one its sample is ready and the blocking read returns immediately.
  const int s = s_next;                            // 0..3: shorts (mux 0..3)
  const int l = TOF_SHORT_COUNT + s_next;          // 4..7: longs  (mux 4..7)
  s_next = (s_next + 1) % TOF_SHORT_COUNT;
  poll_one(s);
  poll_one(l);
  if (l == 4 || l == 5) {
    const TofRawDiag& g = s_diag[diag_slot(l)];
    emit_tofraw(l == 4 ? "fl" : "fr", g.raw_mm, g.status, g.input_mm, s_dist[l], g.sig, g.amb, g.spads);
  }

  out.lf = s_dist[0];   // short, mux 0 — left-front
  out.lb = s_dist[1];   // short, mux 1 — left-back
  out.rf = s_dist[2];   // short, mux 2 — right-front
  out.rb = s_dist[3];   // short, mux 3 — right-back
  out.fl = s_dist[4];   // long,  mux 4 — front-left
  out.fr = s_dist[5];   // long,  mux 5 — front-right
  out.rl = s_dist[6];   // long,  mux 6 — rear-left
  out.rr = s_dist[7];   // long,  mux 7 — rear-right

  // Preserve the radial front pair BEFORE the overlay below folds the matrix in.
  // This is the host's only independent front opinion (see TofMm in context.h).
  out.fl_radial = out.fl;
  out.fr_radial = out.fr;
  out.rl_radial = out.rl;
  out.rr_radial = out.rr;

#if MOTION_TOF_MATRIX_PRESENT
  // Matrix overlays: min-combine with the radial pairs (nearest wins). A rear
  // module that is not fitted reads -1, which leaves rl/rr radial-only.
  int16_t mfl, mfr, mrl, mrr;
  tof_matrix_read(&mfl, &mfr);
  out.fl = tof_matrix_combine(out.fl, mfl);
  out.fr = tof_matrix_combine(out.fr, mfr);
  tof_matrix_read_rear(&mrl, &mrr);
  out.rl = tof_matrix_combine(out.rl, mrl);
  out.rr = tof_matrix_combine(out.rr, mrr);
#endif
}

#else
// ===========================================================================
// STUB — no radial ToF sensors wired. Rear/side fields report a clear room.
// WITHOUT the matrix: obstacle avoidance is fully inactive in this build.
// WITH the matrix (MOTION_TOF_MATRIX_PRESENT=1): the front 8x8 OWNS fl/fr —
// including an honest -1 while initializing (~6 s after boot) or errored — so
// the FRONT stop/slow reflex is real; reversing remains unprotected.
// ===========================================================================
void hal_tof_init() {
#if MOTION_TOF_MATRIX_PRESENT
  tof_matrix_init();        // deferred background init (~5 s settle off this path)
#endif
}

void hal_read_tof(TofMm& out) {
  out.fl = out.fr = out.rl = out.rr = 4000;   // long pairs: room reads clear
  out.lf = out.lb = out.rf = out.rb = 1500;   // short pairs: no walls in range
  // No radial array in this build: say so honestly rather than echoing fl/fr,
  // which would hand the host a "second opinion" that is the same sensor.
  out.fl_radial = out.fr_radial = -1;
  out.rl_radial = out.rr_radial = -1;
#if MOTION_TOF_MATRIX_PRESENT
  // The matrix is the ONLY front sensor here: it owns fl/fr outright, so a dead
  // or still-initializing matrix shows as -1 in telemetry (visible in the GUI
  // radar) instead of hiding behind the stub's fictional 4000-clear.
  tof_matrix_read(&out.fl, &out.fr);
  // A fitted rear matrix replaces the stub's fictional rear clear.
  int16_t mrl, mrr;
  tof_matrix_read_rear(&mrl, &mrr);
  out.rl = tof_matrix_combine(out.rl, mrl);
  out.rr = tof_matrix_combine(out.rr, mrr);
#endif
}
#endif  // MOTION_TOF_PRESENT
