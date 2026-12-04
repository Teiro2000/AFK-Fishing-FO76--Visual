AFK Fishing FO76 - Visual version

Requirements
- Python 3 with: pip install mss numpy
- AutoHotkey v2 (autohotkey.com) - presses the keys and runs the EasyFishing
  minigame macro
- Fishing.ba2 installed (draws the pink marker EasyFishing and this script rely on)
- Nuka Quantum Bobber


1. Under Game settings disable C.A.M.P. Weather and Intense Weather Effects
2. Walk up to water and enter fishing mode
3. Double-click "Start Fishing.bat" and press Start
   (or run "Fishing Script/autoFish.py" for the console version)

How it works
- "E) CAST" on screen               -> press E to cast
- Bobber floating                   -> wait
- Bobber pulled under or dragged    -> press E to reel, EasyFishing plays the minigame
- Catch screen "E) CONTINUE"        -> press E to skip it
- Back to "E) CAST"                 -> repeat

Settings
The window starts as a small always-on-top overlay in the bottom-left of the
game. Untick "Always on top" to see the settings, change a value and press
"Apply & save". "Reset defaults" puts everything back. Settings are saved in
Fishing Script/settings.json.

  Setting        Default  What it does
  Monitor          0      0 = the monitor Fallout 76 is on (found by its
                          window). 1, 2... = that monitor. The log shows
                          which one is used when you press Start
  Game width       0      0 = the monitor's resolution. Set these if you
  Game height      0      change monitors and want to be explicit, or if
                          the game runs at a different resolution than the
                          monitor (e.g. 2560 x 1440, 3840 x 2160)

Everything else (timings, bite detection, minigame pixels) scales with the
resolution automatically and is set in DEFAULT_SETTINGS in
Fishing Script/autoFish.py.
