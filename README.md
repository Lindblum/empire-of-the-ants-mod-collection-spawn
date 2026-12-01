# Empire of the Ants – Mod Collection

UE4SS Lua mods for Empire of the Ants, plus the research tools used to build them. The camera modes, stereo 3D, hub labels and the paused frame rate cap (`PauseThrottle`) are in `../empire-of-the-ants-mod-camera`, and the cheats are in `../empire-of-the-ants-mod-cheats`.

## Mods

| Mod | What it does | Keys |
|---|---|---|
| `BestiarySpawn` | Adds a **Spawn** button to the Collection menu (Bestiary, Scans, Butterflies, Golden Beetles). Spawns the selected entry, passive, in front of you. | **F** / gamepad **A** spawn · **F9** remove all spawns · **Ctrl+F11** animation dump (research) |

None of the mods change game files. Everything is edited in memory while the game runs.

### BestiarySpawn: how things are spawned

The status text next to the button says which method was used:

- **creature:** the game's own blueprint (mantis, big spider, rhino beetle, slug, glow worm, jumping spider, water strider, car) or a flyer (firefly, dragonfly, butterfly, bumblebee, wasp). These have their own animation and AI.
- **animated model:** creatures the game draws as crowds (ants, termites, beetles, ladybugs, firebugs, pillbugs, aphids, hornets, baby spiders, golden tortoise beetles). These play their idle clip, which the mod drives itself. Paussus, the snail and the queens play their skeletal idle.
- **model:** a frozen model. This is the fallback if the animation can't be set up.
- **object:** scans.

The crowd creatures use vertex animation: one texture row per frame, with every clip stored back to back. Each copy reads 11 per-instance numbers that select its frame. The layout of those numbers and each body's idle clip are documented in `main.lua` under "Vertex animation". Ctrl+F11 records the numbers of live creatures to `Mods\BestiarySpawn\agent_dump.txt`.

No source has been found yet for the Black Ant nest gunner, Termite nest gunner, Termite queen, caterpillar and fly, so these have no button.

## Install

1. Install [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) into `Empire\Binaries\Win64` (the release in `third_party/UE4SS` is the one these mods are tested with).
2. Copy the folders you want from `mods\` into `Empire\Binaries\Win64\ue4ss\Mods\`. Each has an `enabled.txt`, so it loads at startup.

**Uninstall:** delete the mod's folder. Logs go to `ue4ss\UE4SS.log` with a `[ModName]` tag. **Ctrl+R** reloads all mods while the game runs.

## Repository

| Path | |
|---|---|
| `mods/` | The mods. |
| `research/` | Game data dumps and scripts: creature and mission tables (`build_creatures.py`, `build_xlsx.py`), interactive Leaflet maps of every level (`build_leaflet.py`, `terrain.py`, `meshrelief.py`), and the hub label data (`gen_hub_labels.py` writes `hub_label_data.lua` into the HubLabels mod in the camera repo). `CXXHeaderDump/` is UE4SS's header dump of the game. |
| `tools/exporter/` | CUE4Parse asset exporter: `Exporter <PaksDir> <OutDir> --usmap tools/mappings/Empire_v3.usmap [--json-only] <package prefix>...` (UE 5.4). |
| `tools/gltf/` | Builds `.glb` models from exported meshes and animations. |
| `tools/mappings/` | `.usmap` mappings for the exporter (`Empire_v3.usmap` is the one it reads). |
| `exports/` | Exported game assets (not in git). |

Extracted game data, exports and third-party binaries are listed in `.gitignore`.
