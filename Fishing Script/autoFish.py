import ctypes
import ctypes.wintypes as wintypes
import glob
import math
import os
import re
import subprocess
import threading
import time

import mss
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Admin installs go to Program Files, per-user installs to LocalAppData
AHK_DIRS = [
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "AutoHotkey"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "AutoHotkey"),
]


def find_ahk_v2():
    """Path to the AutoHotkey v2 interpreter, or None.

    Run directly rather than through the AutoHotkeyUX.exe launcher, so the
    EasyFishing process we start is the one we can stop again.
    """
    for ahk_dir in AHK_DIRS:
        exe = os.path.join(ahk_dir, "v2", "AutoHotkey64.exe")
        if os.path.exists(exe):
            return exe
        # Extra versions installed through the launcher go in e.g. v2.0.19
        found = glob.glob(os.path.join(ahk_dir, "v2*", "AutoHotkey64.exe"))
        if found:
            # Newest first (compare numerically so 2.0.19 beats 2.0.9)
            return max(found, key=lambda p: [int(n) for n in re.findall(
                r"\d+", os.path.basename(os.path.dirname(p)))])
    return None


def run_ahk(script, *args):
    return subprocess.Popen([find_ahk_v2(), os.path.join(SCRIPT_DIR, script), *map(str, args)],
                            cwd=SCRIPT_DIR)


GAME_EXE = "fallout76.exe"


def find_game_window():
    """Screen rect (left, top, right, bottom) of the Fallout 76 window, or None.

    Call after creating an mss.MSS(): that makes the process DPI aware, so
    this rect is in the same physical pixels mss captures in.
    """
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def check(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if process:
            path = ctypes.create_unicode_buffer(260)
            size = wintypes.DWORD(260)
            if (kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
                    and os.path.basename(path.value).lower() == GAME_EXE):
                rect = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                if rect.right > rect.left and rect.bottom > rect.top:
                    found.append((rect.left, rect.top, rect.right, rect.bottom))
            kernel32.CloseHandle(process)
        return True

    user32.EnumWindows(check, 0)
    # The game can own small helper windows too - take the biggest
    return max(found, key=lambda r: (r[2] - r[0]) * (r[3] - r[1])) if found else None


def pick_monitor(sct, choice=0):
    """Returns (index, monitor, how) to watch; how is "setting", "game" or
    "primary".

    choice 0 = the monitor the Fallout 76 window is on, falling back to the
    primary one (the monitor at 0,0) if the game isn't found. 1, 2... picks
    that mss monitor. mss lists monitors in Windows' order, which isn't
    necessarily primary first.
    """
    monitors = sct.monitors[1:]
    if 1 <= choice <= len(monitors):
        return choice, monitors[choice - 1], "setting"
    game = find_game_window()
    if game:
        def overlap(m):
            w = min(game[2], m["left"] + m["width"]) - max(game[0], m["left"])
            h = min(game[3], m["top"] + m["height"]) - max(game[1], m["top"])
            return max(w, 0) * max(h, 0)
        best = max(range(len(monitors)), key=lambda i: overlap(monitors[i]))
        if overlap(monitors[best]):
            return best + 1, monitors[best], "game"
    for i, m in enumerate(monitors):
        if m["left"] == 0 and m["top"] == 0:
            return i + 1, m, "primary"
    return 1, monitors[0], "primary"


# All coordinates below are for 1920x1080, relative to the game's monitor,
# and get scaled to its size (game in borderless fullscreen, 16:9 HUD).
# Values were calibrated from real screenshots: the "E) CAST" prompt starts
# ~100px further left than "E) START REELING", and the floating bobber is a
# small cyan blob.
BASE_HEIGHT = 1080

# Fishing.ba2 draws a pink marker at the top-left corner while in fishing mode
# (5x5 at 1080p, bigger at higher resolutions - so (2, 2) is always inside it)
MARKER_POS = (2, 2)
MARKER_RGB = (0xF7, 0xA0, 0xB5)
MARKER_TOLERANCE = 20

# Left part of the prompt bar - only has white text when it says "E) CAST"
CAST_ZONE = {"left": 580, "top": 1022, "width": 80, "height": 30}

# Water area. Starts below the horizon so the bobber hanging from the rod
# tip (before casting) isn't counted.
WATER_ZONE = {"left": 0, "top": 560, "width": 1920, "height": 440}

# Whole prompt bar, to recognise the catch screen ("E) CONTINUE  X) INSPECT
# V) TOGGLE CAMERA  TAB) EXIT") by where its text ends: always x=1278, which
# no other prompt does (START REELING 1233, ROTATE 1210, CAST ~1380). The
# left edge wobbles (600-642) with stray bright pixels, so it's checked loosely.
PROMPT_BAND = {"left": 340, "top": 1022, "width": 1240, "height": 30}
CATCH_LEFT = (580, 665)
CATCH_RIGHT = (1268, 1288)

# The catch screen closes by itself 5.1-5.4s after it appears; pressing E
# (CONTINUE) skips that wait. Press once it's been up CATCH_CONFIRM, retry
# once if it's still up CATCH_RETRY later, and never press later than
# CATCH_LAST_PRESS after it appeared, so the E can't land on the next prompt.
CATCH_CONFIRM = 0.3
CATCH_RETRY = 2.0
CATCH_LAST_PRESS = 3.5

# A cast normally clears the CAST prompt within ~1s (seen 0.73-1.03s). If it
# stays up the whole time for this long, the E didn't register - press again.
CAST_RETRY = 2.0
CAST_MAX_RETRIES = 2

POLL = 0.03

# Tunable settings - the GUI exposes these and saves them to settings.json
DEFAULT_SETTINGS = {
    "cast_min_white": 100,      # seen: 392 when showing, 0 otherwise
    "bobber_min_pixels": 5,     # seen: ~30 for a mid-distance bobber, 0 after a bite
    # Bobber must be gone/pulled this long before reeling. Nibbles (bobber
    # dips under and pops back up) were seen lasting up to 0.13s
    "bite_confirm": 0.3,
    # A bite either pulls the bobber under or drags it away from where it
    # settled. Seen: <7px of normal bobbing (rare 1-frame spikes to 26px),
    # 70-110px while a fish is pulling
    "bite_move": 40,
    "cast_settle": 4,           # time for the bobber to land after casting
    "no_bobber_timeout": 10,    # bobber never showed up after casting -> reel in and retry
    "max_wait": 60,             # no bite after this long -> reel in and recast (slowest seen: 27.8s)
    "minigame_timeout": 60,     # give up waiting for "CAST" after reeling
    "cast_delay": 0.5,          # pause after "CAST" appears before casting (false flickers: up to 0.2s)
    "skip_catch_screen": 1,     # 1 = press E on the catch screen instead of waiting ~5s for it to close
    # Pixel positions EasyFishing reads in the mod's corner squares, 0 = work
    # out from the resolution ((2,2) / (7,7) at 1080p)
    "minigame_square1": 0,
    "minigame_square2": 0,
    # 0 = watch the monitor Fallout 76 is on; 1, 2... = that monitor
    "monitor": 0,
    # The game's resolution, 0 = the monitor's own size. Set these if the game
    # runs at a different resolution than the monitor (e.g. windowed)
    "game_width": 0,
    "game_height": 0,
}
# Pixel counts are compared as 1080p-equivalents (divided by scale^2), so
# cast_min_white / bobber_min_pixels work at any resolution

STATE_PAUSED = "paused"        # not in fishing mode
STATE_IDLE = "idle"            # waiting for the "CAST" prompt
STATE_CASTING = "casting"      # cast pressed, bobber landing
STATE_WAITING = "waiting"      # bobber floating, watching for a bite
STATE_REELING = "reeling"      # EasyFishing is playing the minigame


def press_e():
    run_ahk("press_e.ahk")


class Screen:
    # mss handles are per-thread, so create this in the thread that uses it
    def __init__(self, monitor_choice=0, width=0, height=0):
        self.sct = mss.MSS()
        self.monitor_index, mon, self.monitor_how = pick_monitor(self.sct, monitor_choice)
        self.monitor_count = len(self.sct.monitors) - 1
        self.offset = (mon["left"], mon["top"])
        # A resolution set in the settings wins over the monitor's size, but
        # can't be bigger than the monitor (nothing to capture past its edge)
        self.width = min(width, mon["width"]) if width > 0 else mon["width"]
        self.height = min(height, mon["height"]) if height > 0 else mon["height"]
        self.resolution_set = width > 0 or height > 0
        self.clamped = width > mon["width"] or height > mon["height"]
        self.scale = self.height / BASE_HEIGHT
        self.area_scale = self.scale ** 2

        # The prompt bar is centred, so scale CAST_ZONE around the middle
        # of the screen (keeps it right on non-16:9 monitors too)
        sc = self.scale
        self.cast_zone = {
            "left": round(self.width / 2 + (CAST_ZONE["left"] - 960) * sc),
            "top": round(CAST_ZONE["top"] * sc),
            "width": round(CAST_ZONE["width"] * sc),
            "height": round(CAST_ZONE["height"] * sc),
        }
        self.water_zone = {
            "left": 0,
            "top": round(WATER_ZONE["top"] * sc),
            "width": self.width,
            "height": round(WATER_ZONE["height"] * sc),
        }
        self.prompt_band = {
            "left": round(self.width / 2 + (PROMPT_BAND["left"] - 960) * sc),
            "top": round(PROMPT_BAND["top"] * sc),
            "width": round(PROMPT_BAND["width"] * sc),
            "height": round(PROMPT_BAND["height"] * sc),
        }

    def describe(self):
        how = "set in settings" if self.resolution_set else "from the monitor"
        return (f"monitor {self.monitor_index} of {self.monitor_count}, {self.width}x{self.height} "
                f"{how}, at ({self.offset[0]},{self.offset[1]}) (scale {self.scale:.2f}x)")

    def easy_fishing_squares(self, settings):
        # ceil matches EasyFishing's documented values: 7 at 1080p, 10 at 1440p
        square1 = settings["minigame_square1"] or 2
        square2 = settings["minigame_square2"] or math.ceil(7 * self.scale)
        return square1, square2

    def grab(self, zone):
        region = dict(zone)
        region["left"] += self.offset[0]
        region["top"] += self.offset[1]
        # mss returns BGRA
        return np.asarray(self.sct.grab(region))[..., 2::-1].astype(np.int16)

    def in_fishing_mode(self):
        x, y = MARKER_POS
        px = self.grab({"left": x, "top": y, "width": 1, "height": 1})[0, 0]
        return all(abs(int(c) - t) <= MARKER_TOLERANCE for c, t in zip(px, MARKER_RGB))

    def cast_white_pixels(self):
        img = self.grab(self.cast_zone)
        return round((img.min(axis=2) > 200).sum() / self.area_scale)

    def is_catch_screen(self):
        img = self.grab(self.prompt_band)
        xs = np.nonzero((img.min(axis=2) > 200).any(axis=0))[0]
        if not len(xs):
            return False
        # Back to 1080p x coordinates, measured from the centre like the HUD
        to_1080 = lambda x: 960 + (x + self.prompt_band["left"] - self.width / 2) / self.scale
        left, right = to_1080(xs[0]), to_1080(xs[-1])
        return CATCH_LEFT[0] <= left <= CATCH_LEFT[1] and CATCH_RIGHT[0] <= right <= CATCH_RIGHT[1]

    def bobber(self, exclude=None):
        """Returns (pixel count, position) of the bobber; position is None
        when nothing is found. Both are in 1080p units, like the settings."""
        zone = self.water_zone
        img = self.grab(zone)
        if exclude:
            # Blank out an overlay window (e.g. the GUI) so it isn't
            # mistaken for, or hide, the bobber. Rect is in screen coords.
            left, top, right, bottom = exclude
            x0 = max(left - self.offset[0] - zone["left"], 0)
            y0 = max(top - self.offset[1] - zone["top"], 0)
            x1 = right - self.offset[0] - zone["left"]
            y1 = bottom - self.offset[1] - zone["top"]
            if x1 > 0 and y1 > 0:
                img[y0:y1, x0:x1] = 0
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        cyan = (g > 150) & (b > 150) & (g - r > 40) & (b - r > 40)
        ys, xs = np.nonzero(cyan)
        if not len(xs):
            return 0, None
        # Median rather than mean, so a few stray cyan specks don't shift it
        pos = ((np.median(xs) + zone["left"]) / self.scale,
               (np.median(ys) + zone["top"]) / self.scale)
        return round(len(xs) / self.area_scale), pos


class Fisher:
    """Runs the fishing loop on a background thread.

    on_log(msg) is called for log lines, and the latest detection values are
    readable from the attributes below - both from the worker thread, so a
    GUI should poll rather than touch widgets from the callback.
    """

    def __init__(self, settings=None, on_log=print):
        self.settings = dict(DEFAULT_SETTINGS, **(settings or {}))
        self.on_log = on_log
        self._stop = threading.Event()
        self._thread = None
        self._easy_fishing = None

        self.state = STATE_IDLE
        self.catches = 0
        self.fishing_mode = False
        self.cast_white = 0
        self.catch_screen = False
        self.bobber_px = 0
        self.bobber_pos = None
        self.bobber_moved = None     # distance from where it settled, while waiting
        self.started_at = None
        # Screen rect (left, top, right, bottom) to ignore when looking for
        # the bobber - the GUI sets this to its own window
        self.exclude_rect = None
        self.monitor_rect = None     # (left, top, right, bottom) of the watched monitor, once started

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._easy_fishing and self._easy_fishing.poll() is None:
            self._easy_fishing.terminate()
            self.log("Closed EasyFishing")
        self._easy_fishing = None

    def log(self, msg):
        self.on_log(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def _press_e(self, reason):
        self.log(f"{reason} - pressing E")
        press_e()

    def _set_state(self, new_state):
        if new_state != self.state:
            self.state = new_state
            self._last_state_change = time.time()
            self.log(f"State: {new_state}")

    def _start_easy_fishing(self, screen):
        square1, square2 = screen.easy_fishing_squares(self.settings)
        # EasyFishing reads pixels in whole-desktop coordinates, so shift
        # everything onto the game's monitor
        ox, oy = screen.offset
        tooltip = (ox + round(1650 * screen.scale), oy + round(520 * screen.scale))
        self.log(f"Launching EasyFishing.ahk - squares ({square1},{square1}) / ({square2},{square2})")
        self._easy_fishing = run_ahk("EasyFishing.ahk", ox + square1, oy + square1,
                                     ox + square2, oy + square2, *tooltip)
        if self._stop.wait(1.5):  # give it time to load and register the F5 hotkey
            return
        self.log("Starting EasyFishing loop (F5)")
        run_ahk("press_f5.ahk")

    def _run(self):
        screen = Screen(int(self.settings["monitor"]),
                        int(self.settings["game_width"]), int(self.settings["game_height"]))
        self.monitor_rect = (screen.offset[0], screen.offset[1],
                             screen.offset[0] + screen.width, screen.offset[1] + screen.height)
        self.started_at = time.time()
        self._last_state_change = time.time()
        self.state = STATE_IDLE
        self._reset_bobber()
        self._reset_catch()
        self._cast_seen_since = None
        self._cast_retries = 0
        self._cast_cleared = True

        if not find_ahk_v2():
            self.log("AutoHotkey v2 not found - install it from autohotkey.com and press Start again")
            return
        self.log(f"Screen: {screen.describe()}")
        if screen.clamped:
            self.log("The resolution in the settings is bigger than the monitor - using the monitor's size instead")
        if screen.monitor_how == "primary":
            self.log("Fallout 76 window not found - watching the primary monitor. "
                     "Start the game first, or pick a monitor in the settings")
        self._start_easy_fishing(screen)
        self.log("Watching the screen")
        while not self._stop.is_set():
            self.fishing_mode = screen.in_fishing_mode()
            self.cast_white = screen.cast_white_pixels()
            self.catch_screen = screen.is_catch_screen()
            self.bobber_px, self.bobber_pos = screen.bobber(self.exclude_rect)
            if self.fishing_mode:
                if self.state == STATE_PAUSED:
                    self._set_state(STATE_IDLE)
                self._tick()
            elif self.state != STATE_PAUSED:
                self.log("Not in fishing mode (no pink marker) - pausing")
                self._set_state(STATE_PAUSED)
            self._stop.wait(POLL)
        self.log("Stopped")

    def _reset_bobber(self):
        self._bobber_seen = False
        self._bite_since = None
        self._rest_pos = None
        self.bobber_moved = None

    def _reset_catch(self):
        self._catch_first = None     # when the catch screen first showed this reel
        self._catch_since = None     # start of the current unbroken sighting
        self._catch_presses = 0
        self._catch_last_press = None

    def _reel(self, reason):
        self._press_e(reason)
        self._reset_catch()
        self._set_state(STATE_REELING)

    def _skip_catch_screen(self, now):
        if not self.catch_screen:
            self._catch_since = None
            return
        if self._catch_first is None:
            self._catch_first = now
        if self._catch_since is None:
            self._catch_since = now
        if now - self._catch_first > CATCH_LAST_PRESS:
            return
        if self._catch_presses == 0 and now - self._catch_since >= CATCH_CONFIRM:
            self._press_e("Catch screen - skipping it")
        elif self._catch_presses == 1 and now - self._catch_last_press >= CATCH_RETRY:
            self._press_e("Catch screen still showing - skipping again")
        else:
            return
        self._catch_presses += 1
        self._catch_last_press = now

    def _tick(self):
        s = self.settings
        now = time.time()
        elapsed = now - self._last_state_change
        cast_prompt = self.cast_white >= s["cast_min_white"]

        if self.state == STATE_REELING and s["skip_catch_screen"]:
            self._skip_catch_screen(now)

        if self.state in (STATE_IDLE, STATE_REELING):
            if cast_prompt:
                if self._cast_seen_since is None:
                    self._cast_seen_since = now
                if now - self._cast_seen_since >= s["cast_delay"]:
                    self._press_e("Casting")
                    self._cast_seen_since = None
                    self._cast_retries = 0
                    self._cast_cleared = False
                    self._reset_bobber()
                    self._set_state(STATE_CASTING)
            else:
                self._cast_seen_since = None
                if self.state == STATE_REELING and elapsed >= s["minigame_timeout"]:
                    self.log("Never got back to the CAST prompt - resetting")
                    self._set_state(STATE_IDLE)
            return

        bobber = self.bobber_px >= s["bobber_min_pixels"]

        if self.state == STATE_CASTING:
            # Only retry if the CAST prompt never went away since the press -
            # a short flicker after a good cast mustn't cast twice
            if not cast_prompt:
                self._cast_cleared = True
            elif (not self._cast_cleared and elapsed >= CAST_RETRY
                    and self._cast_retries < CAST_MAX_RETRIES):
                self._cast_retries += 1
                self._press_e(f"CAST prompt still showing - casting again ({self._cast_retries}/{CAST_MAX_RETRIES})")
                self._last_state_change = now   # restart the settle timer
                return
            if bobber:
                self._bobber_seen = True
            if elapsed >= s["cast_settle"]:
                self._set_state(STATE_WAITING)
            return

        # STATE_WAITING - a bite either pulls the bobber under (gone) or drags
        # it away from where it settled
        bite = None
        if bobber:
            self._bobber_seen = True
            x, y = self.bobber_pos
            if self._rest_pos is None:
                self._rest_pos = (x, y)
            rx, ry = self._rest_pos
            self.bobber_moved = math.hypot(x - rx, y - ry)
            if self.bobber_moved > s["bite_move"]:
                bite = f"bobber pulled {self.bobber_moved:.0f}px"
            else:
                # Follow slow drift so the resting spot stays accurate
                self._rest_pos = (rx * 0.95 + x * 0.05, ry * 0.95 + y * 0.05)
        elif self._bobber_seen:
            bite = "bobber went under"

        if bite is None:
            self._bite_since = None
        else:
            if self._bite_since is None:
                self._bite_since = now
            if now - self._bite_since >= s["bite_confirm"]:
                self.catches += 1
                self._reel(f"Bite #{self.catches} ({bite})! Reeling in")
                return

        if not self._bobber_seen and elapsed >= s["no_bobber_timeout"]:
            self._reel("Couldn't find the bobber - reeling in to recast")
        elif elapsed >= s["max_wait"]:
            self._reel(f"No bite after {s['max_wait']}s - reeling in to recast")


def main():
    fisher = Fisher()
    fisher.start()
    print("Press Ctrl+C to stop...")
    last_debug = 0.0
    try:
        while fisher.running:
            if time.time() - last_debug >= 1.0:
                print(f"[debug] state={fisher.state} cast_white={fisher.cast_white} "
                      f"bobber_px={fisher.bobber_px} moved={fisher.bobber_moved}")
                last_debug = time.time()
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    fisher.stop()


if __name__ == "__main__":
    main()
