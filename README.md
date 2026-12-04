# alien-sandbox

A sandbox for the [ALIEN](https://github.com/chrxh/alien) artificial-life simulator:
worlds, weather, genomes and a live dashboard, driven through ALIEN's MCP server at
`http://127.0.0.1:8765/mcp`.

## Layout

```
worlds/
  drifting_curl_pond/   versioned feeder layout and slow pulse driver
  stone_pond/            current world
    Stone_Pond_seeded.settings.json   live settings (weather, sources, parameters)
    Stone_Pond_seeded.sim             seeded world save
    Stone_Pond.settings.json          empty-world settings
    Stone_Pond_empty.sim              empty world, current rock layout (divider.py)
    archive/                          earlier checkpoints: pinned, pinned2, pinned3,
                                      old_rocks, full_rocks
  primordial_bayou/      previous world (settings + initial/final saves)
  primordial_early/      first experiments (primordial_*.sim)
backups/
  stone_pond_2026-12-02/ full backup: settings, scripts, README (the .sim is untracked)
genomes/                 Primitive_Plant/Herbivore.genome (used by tools/seed.py),
                         evolved and hand-built genomes
snapshots/               auto-saves (gitignored)
docs/                    diagrams, dashboard design prompt
tools/                   scripts (see below)
```

`.sim` files and `snapshots/` are gitignored because of their size, so only the
settings, genomes and scripts are in git.

See the [Drifting Curl Pond project](worlds/drifting_curl_pond/README.md) for setup and customization.

## Tools

All scripts talk to ALIEN through `tools/alien_mcp.py`. Run them from `tools/`.
Background scripts log to `<name>.log` next to themselves and stop when you create
`<name>.stop` there.

| Script | What it does |
| --- | --- |
| `wanderer.py` | background: turns the Drifter every ~30 min, flickers the Spring |
| `dashboard/server.py` | web dashboard at http://localhost:8770 |
| `seed.py` | `python seed.py plants|herbivores <count>` |
| `divider.py` | builds the current rock wall on a rock-free world |
| `scatter.py`, `walls.py`, `rocks.py` | rock placement (rocks.py still provides helpers) |
| `streams.py`, `streams_sync.py` | stream force-field layers |
| `world_driver.py` | merged tornado + drifter driver (obsolete, tornado removed) |
| `tornado.py`, `drifter.py`, `storm_pulse.py`, `comet_driver.py`, `pond_beacon.py` | retired drivers, kept for reference |

## License

MIT, see [LICENSE](LICENSE). ALIEN itself is a separate project under its own license.
