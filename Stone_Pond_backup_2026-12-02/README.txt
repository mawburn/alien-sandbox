Stone Pond backup, 2026-12-02

Stone_Pond.sim            the whole world: creatures, rocks, and all settings, layers and radiation sources
Stone_Pond.settings.json  only the settings: weather/forces (streams, mud, tornado), light sources, parameters
tools\                    the scripts that make things move

To restore:
  - Everything: open Stone_Pond.sim in ALIEN.
  - Only the weather and settings, keeping the current creatures: load Stone_Pond.settings.json.
  - Then start the moving parts (from the tools folder):
      python tornado.py    the tornado turns, holds things, then lets them go (stop: create tornado.stop)
      python drifter.py    the drifting push layer (stop: create drifter.stop)
Without the scripts the tornado stands still in its holding setting.
