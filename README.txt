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
The window starts as a small always-on-top overlay. Untick "Always on top" to
see the settings, change a value and press "Apply & save". "Reset defaults"
puts everything back. Settings are saved in Fishing Script/settings.json.

  Setting                  Default  What it does
  Bobber min pixels          5      Smallest bobber that counts as seen. Lower it
                                    if a far-away bobber isn't detected
  CAST prompt min pixels     100    White pixels needed to count as "E) CAST"
  Bite pull distance (px)    40     Bobber dragged this far from where it settled
                                    = bite. Normal bobbing is under ~25px. Lower
                                    it if pulls are missed, raise it if it reels
                                    when nothing bit
  Bite confirm (s)           0.3    Bobber must stay under/pulled this long before
                                    reeling, so nibbles (under 0.15s) are ignored
  Cast delay (s)             0.5    Pause after "E) CAST" appears before casting
  Cast settle (s)            4      Time for the bobber to land after casting
  Max wait for bite (s)      60     Reel in and recast if nothing bites by then
  No bobber timeout (s)      10     Recast if the bobber is never found
  Minigame timeout (s)       60     Give up waiting for "E) CAST" after reeling
  Skip catch screen          1      1 = press E on the catch screen, 0 = let it
                                    close by itself (~5s)
  Minigame square 1 / 2      0      Pixel positions EasyFishing reads. 0 = worked
                                    out from your resolution (2 / 7 at 1080p,
                                    2 / 10 at 1440p, 2 / 14 at 4K)

Pixel settings are in 1080p units and scale with your resolution
automatically, so the defaults work on 1440p and 4K too.
