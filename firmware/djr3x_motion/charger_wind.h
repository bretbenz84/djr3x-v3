// charger_wind.h: how far the base has turned since it was plugged in, and the turn rate that still
// stops in time at the cord's limit.
//
// Owner, December 6 2026: "I'd like the robot to be able to turn 270 degrees max while plugged in"
// ... "no driving, only in-place turns". Since 0.2.20 (November 18) a telepresence caller may turn
// him in place on the charger; nothing bounded how far, so turns kept winding the cord around him.
// Now the net turn since the charger latch came on stays within CHARGER_SPIN_MAX_DEG either way of
// the heading he was plugged in at: past it he turns back, never further.
//
// Turning is counted from the gyro when it works (the wheels slip and carpet shortens their turns),
// else from the wheel encoders, and only while the base is turning, so hours on the charger do not
// add the gyro's small drift. Pure: no I2C, NVS or clock here.
#pragma once
#include <math.h>

static const float CHARGER_WIND_DONE_DEG   = 1.0f;   // closer than this to the limit counts as there
static const float CHARGER_WIND_JUMP_DEG   = 20.0f;  // one control tick turns at most ~2.3°; more is a gyro restart
static const float CHARGER_WIND_TURNING_RADS = 0.02f; // encoder turn rate that counts as turning (~1°/s)

struct ChargerWind {
  float yaw_last = 0.0f;   // gyro yaw at the last tick (deg)
  bool  yaw_valid = false; // yaw_last is from the gyro at the previous tick
};

static inline float charger_wind_wrap(float d) {
  while (d > 180.0f) d -= 360.0f;
  while (d <= -180.0f) d += 360.0f;
  return d;
}

// Add this tick's turn (deg, + = counter-clockwise) to wound_deg. turning: the wheels are driven or
// measured turning this tick; otherwise the gyro is only re-anchored.
static inline float charger_wind_track(ChargerWind& w, float wound_deg, bool turning,
                                       bool imu_ok, float imu_yaw_deg, float odom_ang_rads, float dt) {
  if (imu_ok) {
    const float d = w.yaw_valid ? charger_wind_wrap(imu_yaw_deg - w.yaw_last) : 0.0f;
    w.yaw_last = imu_yaw_deg;
    w.yaw_valid = true;
    if (turning && fabsf(d) < CHARGER_WIND_JUMP_DEG) wound_deg += d;
    return wound_deg;
  }
  w.yaw_valid = false;
  if (turning) wound_deg += odom_ang_rads * dt * 180.0f / (float)M_PI;
  return wound_deg;
}

// The turn rate (rad/s, + = counter-clockwise) allowed toward ang: unchanged away from the limit,
// slowed so the base can still stop by it at accel_ang (rad/s^2), zero once there.
static inline float charger_wind_cap(float ang, float wound_deg, float limit_deg, float accel_ang) {
  if (ang == 0.0f) return 0.0f;
  const float room_deg = ang > 0.0f ? limit_deg - wound_deg : limit_deg + wound_deg;
  if (room_deg <= CHARGER_WIND_DONE_DEG) return 0.0f;
  if (accel_ang <= 1e-4f) return ang;
  const float vmax = sqrtf(2.0f * accel_ang * room_deg * (float)M_PI / 180.0f);
  return ang > 0.0f ? fminf(ang, vmax) : fmaxf(ang, -vmax);
}
