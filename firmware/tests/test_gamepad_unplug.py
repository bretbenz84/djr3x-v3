"""Compile real firmware battery logic with fake INA226/NVS; never touch hardware."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "djr3x_motion"


class GamepadUnplugTests(unittest.TestCase):
    def test_hold_and_battery_interlock(self):
        with tempfile.TemporaryDirectory(prefix="rex-unplug-test-") as tmp:
            work = Path(tmp)
            for name in ("battery.cpp", "battery.h", "calib.h", "gamepad_unplug.h"):
                shutil.copyfile(FW / name, work / name)
            (work / "Arduino.h").write_text(r'''
#pragma once
#include <stdint.h>
#include <cstdio>
#include <cmath>
static uint32_t clock_ms = 1000;
inline uint32_t millis() { return clock_ms; }
struct SerialMock { void println(const char*) {} };
static SerialMock Serial;
''')
            (work / "Wire.h").write_text(r'''
#pragma once
#include "calib.h"
struct WireMock {
  int reg=0, writes=0, byte=0, value=0;
  float mv=13400, ma=150;
  bool current_ok=true, voltage_ok=true;
  void beginTransmission(int) { writes=0; }
  void write(int v) { if (!writes++) reg=v; }
  int endTransmission(bool=true) { return 0; }
  int requestFrom(int, int) {
    byte=0;
    if (reg==1 && !current_ok) return 0;
    if (reg==2 && !voltage_ok) return 0;
    value = reg==0xfe ? 0x5449 : reg==2 ? int(mv/1.25f) :
        int(ma*BATT_SHUNT_MICROOHM/(BATT_CURRENT_SIGN*2500.0f));
    return 2;
  }
  int read() { return byte++ ? (value & 255) : ((value >> 8) & 255); }
};
static WireMock Wire;
''')
            (work / "Preferences.h").write_text(r'''
#pragma once
#include <cstring>
static float saved_wind = 135.0f;   // "cwind": turned 135° since plugged in, before the reboot
struct Preferences {
  void begin(const char*, bool) {}
  float getFloat(const char* k, float d) { return strcmp(k, "cwind") ? d : saved_wind; }
  bool getBool(const char*, bool) { return true; }
  void putBool(const char*, bool) {}
  void putFloat(const char* k, float v) { if (!strcmp(k, "cwind")) saved_wind = v; }
};
''')
            (work / "context.h").write_text(r'''
#pragma once
#include "calib.h"
#define LOCK_STATE() do {} while (0)
#define UNLOCK_STATE() do {} while (0)
inline float clampf(float x,float a,float b) { return x<a?a:x>b?b:x; }
struct Odom { float ang=0; };
struct Context { bool charging=false; int batt_mv=-1,batt_ma=0,batt_soc=-1; float charger_wind_deg=0; Odom odom; };
static Context g_ctx;
''')
            (work / "pins.h").write_text("")
            (work / "proto_io.h").write_text(r'''
#pragma once
inline void emit_log(const char*,const char*) {}
inline void emit_event_kv(const char*,const char*,const char*) {}
''')
            (work / "test.cpp").write_text(r'''
#include <cassert>
#include "battery.cpp"
#include "gamepad_unplug.h"
void tick(int n=1) { while(n--) { clock_ms+=1000; battery_tick(); } }
void lock() { battery_request_charge_assert(true); tick(); assert(g_ctx.charging); }
int main() {
  GamepadUnplugHold h;
  assert(!h.step(true,true,0));
  assert(!h.step(true,true,1999));
  assert(h.step(true,true,2000));
  assert(!h.step(true,true,8000));
  h.step(false,true,8001);
  h.step(true,true,9000);
  h.step(true,false,10999); // moving a stick restarts the hold
  assert(!h.step(true,true,11000));
  assert(!h.step(true,true,12999));
  assert(h.step(true,true,13000));
  h=GamepadUnplugHold(); // disconnect cancels the old hold
  assert(!h.step(true,true,15000));
  h=GamepadUnplugHold();
  assert(!h.step(true,true,0xffffff00u));
  assert(h.step(true,true,0x6d0u)); // unsigned clock wrap

  battery_init();
  assert(g_ctx.charging); // persisted charger latch survives reboot
  assert(g_ctx.charger_wind_deg == 135.0f); // and so does how far the cord is wound
  Wire.ma=-1000; Wire.mv=14200; tick(30);
  g_ctx.charger_wind_deg = 200.0f; g_ctx.odom.ang = 0.5f; tick();
  assert(saved_wind == 135.0f); // not saved mid-turn
  g_ctx.odom.ang = 0.0f; tick();
  assert(saved_wind == 200.0f); // saved once he stops
  g_ctx.charger_wind_deg = 201.0f; tick();
  assert(saved_wind == 200.0f); // under 2° of change: no NVS write
  g_ctx.charger_wind_deg = 200.0f;
  battery_request_charge_assert(false); tick();
  assert(g_ctx.charging); // still plugged in
  Wire.mv=13400; Wire.ma=150; // physically unplugged; old EMA still negative
  battery_request_charge_assert(false); tick();
  assert(!g_ctx.charging); // next tick, without EMA or 90-second wait
  assert(g_ctx.charger_wind_deg == 0.0f && saved_wind == 0.0f); // unplugging forgets the winding
  tick(5); assert(!g_ctx.charging); // no stale-voltage re-lock

  g_ctx.charger_wind_deg = 50.0f; // stale count from off the charger
  lock(); Wire.ma=-300;
  assert(g_ctx.charger_wind_deg == 0.0f); // plugging in starts the count at zero
  battery_request_charge_assert(false); tick(); assert(g_ctx.charging);
  Wire.ma=150; Wire.mv=14200;
  battery_request_charge_assert(false); tick(); assert(g_ctx.charging);
  Wire.mv=13400; Wire.current_ok=false;
  battery_request_charge_assert(false); tick(); assert(g_ctx.charging);
  Wire.current_ok=true; Wire.voltage_ok=false;
  battery_request_charge_assert(false); tick(); assert(g_ctx.charging);
  Wire.voltage_ok=true;
  // Taper/near-zero and sub-threshold discharge never release the latch.
  Wire.ma=10; tick(120); assert(g_ctx.charging);
  Wire.ma=450; tick(120); assert(g_ctx.charging);
  Wire.ma=-7000; Wire.mv=14200; tick(30); assert(g_ctx.charging);
  // An unplug at 1 A clears in three fresh samples despite the old charge EMA.
  Wire.ma=1000; Wire.mv=13610;
  tick(2); assert(g_ctx.charging);
  tick(); assert(!g_ctx.charging);
  tick(10); assert(!g_ctx.charging); // no stale EMA re-latch; surface charge OK

  lock(); Wire.ma=3000;
  tick(); assert(g_ctx.charging); // lock() already supplied first discharge tick
  Wire.current_ok=false; tick(); assert(g_ctx.charging);
  Wire.current_ok=true; tick(2); assert(g_ctx.charging);
  Wire.voltage_ok=false; tick(); assert(g_ctx.charging);
  Wire.voltage_ok=true; tick(2); assert(g_ctx.charging);
  Wire.ma=10; tick(); assert(g_ctx.charging); // taper resets consecutive proof
  Wire.ma=3000; tick(2); assert(g_ctx.charging);
  tick(); assert(!g_ctx.charging);

  // Replugging locks promptly even while the old display EMA is discharging.
  Wire.ma=-1000; Wire.mv=13400;
  tick(2); assert(!g_ctx.charging);
  tick(); assert(g_ctx.charging);
  Wire.ma=3000; Wire.mv=14200; tick(10);
  assert(g_ctx.charging); // clear charger voltage vetoes automatic discharge release
  Wire.mv=13610; tick(2); assert(g_ctx.charging);
  tick(); assert(!g_ctx.charging);

}
''')
            binary = work / "test"
            subprocess.run(["clang++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", str(work), str(work / "test.cpp"), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
