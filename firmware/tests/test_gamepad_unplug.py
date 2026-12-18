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
  bool present=true, ready=true, current_ok=true, voltage_ok=true;
  void beginTransmission(int) { writes=0; }
  void write(int v) { if (!writes++) reg=v; }
  int endTransmission(bool=true) { return 0; }
  int requestFrom(int, int) {
    byte=0;
    if (!present) return 0;
    if (reg==1 && !current_ok) return 0;
    if (reg==2 && !voltage_ok) return 0;
    value = reg==6 ? (ready ? 8 : 0) : reg==0xfe ? 0x5449 : reg==2 ? int(mv/1.25f) :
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
struct Odom { float ang=0,lin=0; };
struct Wheels { int dl=0,dr=0; };
struct Context { bool charging=false; int batt_mv=-1,batt_ma=0,batt_soc=-1; float charger_wind_deg=0; Odom odom; Wheels wheels; };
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
void sample(int n=1) { while(n--) { clock_ms+=100; battery_tick(clock_ms%1000==0); } }
void tick(int n=1) { sample(n*10); }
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

  Wire.present=false;
  battery_init();
  assert(g_ctx.charging && !battery_present()); // missing probe retains NVS lock
  Wire.present=true;
  battery_init();
  assert(battery_present());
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
  // Repeated bursts spanning the old 1 Hz sample instants, but taper
  // in between. Keep both the lock and cord angle.
  g_ctx.charger_wind_deg = 180;
  Wire.mv=13610;
  for(int i=0;i<10;i++) {
    Wire.ma=2500; sample(9); Wire.ma=10; sample();
    assert(g_ctx.charging && g_ctx.charger_wind_deg==180);
  }
  Wire.ma=3000; g_ctx.wheels.dr=30; tick(7); assert(g_ctx.charging);
  g_ctx.wheels.dr=0; g_ctx.odom.ang=.3f; tick(7); assert(g_ctx.charging);
  g_ctx.odom.ang=0;
  sample(20); assert(g_ctx.charging);
  Wire.current_ok=false; sample(); Wire.current_ok=true;
  sample(20); assert(g_ctx.charging);
  Wire.voltage_ok=false; sample(); Wire.voltage_ok=true;
  sample(20); assert(g_ctx.charging);
  Wire.ready=false; battery_request_charge_assert(false); sample(); Wire.ready=true;
  sample(20); assert(g_ctx.charging);
  clock_ms+=1000; sample(20); assert(g_ctx.charging);
  Wire.ma=-20; battery_request_charge_assert(false); sample(); assert(g_ctx.charging);
  Wire.ma=1000; sample(20); assert(g_ctx.charging);
  sample(); assert(!g_ctx.charging && g_ctx.batt_mv==13610 && g_ctx.batt_ma==1000);
  tick(10); assert(!g_ctx.charging);

  // Current alone locks. Marginal discharge needs six continuous seconds.
  Wire.ma=-1000; Wire.mv=13400;
  sample(2); assert(!g_ctx.charging);
  sample(); assert(g_ctx.charging);
  Wire.ma=600; sample(60); assert(g_ctx.charging);
  sample(); assert(!g_ctx.charging);
  Wire.ma=3000; Wire.mv=14200; sample(3); assert(g_ctx.charging);
  tick(10); assert(g_ctx.charging);
  Wire.mv=13610; tick(2); assert(g_ctx.charging);
  sample(); assert(!g_ctx.charging);
  // Timer wrap during sustained proof cannot unlock early or strand the lock.
  Wire.ma=10; lock();
  clock_ms=0xfffffc18u;
  Wire.ma=3000; sample(20); assert(g_ctx.charging);
  sample(); assert(!g_ctx.charging);
  clock_ms=1000000; tick();
  // Fast interlock polling must not accelerate the SOC ledger.
  battery_request_set_soc(50); tick();
  assert(g_ctx.batt_soc==50);
  float start=s_soc_mah;
  tick(60);
  assert(fabsf(start-s_soc_mah-50.0f)<0.2f);

}
''')
            binary = work / "test"
            subprocess.run(["clang++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", str(work), str(work / "test.cpp"), "-o", str(binary)],
                           check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
