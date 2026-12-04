# Drifting Curl Pond

This project tracks a 4,200 × 3,240 ALIEN scene with a directional blue feeder, a weaker dark feeder, and a periodic drop of high-energy particles in an abstract curl. It shares the parent repository's MCP client in `tools/alien_mcp.py`.

## Start it in ALIEN

1. Enable ALIEN's local MCP server and create or open a paused 4,200 × 3,240 scene.
2. For a new scene, run `python worlds/drifting_curl_pond/scene.py --apply --refill` from the repository root. Later, use `--apply` on its own to update the scene while keeping the current external reserve. Run `scene.py` without flags to inspect the loaded sources.
3. On Windows, run `python worlds/drifting_curl_pond/pulse.py`, then start the simulation in ALIEN. A 60 TPS limit makes 600 steps about ten seconds. Press Ctrl+C in the driver's terminal to stop it, or create `snapshots/drifting-curl-pond.stop` for a background driver. Remove that stop file before restarting.

## Customize and contribute

Edit `scene.json` to change feeder placement, light, reserve, or the drop. Each point in `pulse.points` contains `[dx, dy, vx, vy]`. The offsets are relative to the orange marker. Velocities are in world units per simulation step, with positive Y pointing down. Restart the pulse driver after changing the pattern or interval.

Commit the profile, scripts, and notes in this folder on your feature branch and merge or open a pull request against the parent repository. Keep binary simulation saves in the Git-ignored `snapshots/` directory. The periodic drop runs through the local driver and is recreated from the tracked profile.
