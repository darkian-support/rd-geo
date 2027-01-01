# Red Dust — Greater Harare runtime harness (Godot 4.7, Ticket 008)

Minimal, real-time test harness around the chunked runtime-world export.
It is **not** a gameplay prototype: no cars, traffic, pedestrians,
missions, weapons, inventory or economy. It proves that exported chunks
stream around a walking player without loading the whole AOI.

## Layout

- `project.godot` — Godot **4.7**, GL Compatibility renderer (Android-safe).
- `scenes/main.tscn` — world root, directional light, first-person player.
- `scripts/main.gd` — chunk streamer (radius 1, ≤2 new visual loads/frame,
  threaded `ResourceLoader`), terrain `HeightMapShape3D` collision built
  from `chunk.json` sidecars before visuals arrive, building trimesh
  collision, diagnostic HUD (chunk, loaded count, FPS, static memory),
  debug teleports (keys 1–4), and a `--autotest` mode used by CI/headless
  runs (raycast height probes, eastward boundary-crossing drive, eastern
  teleport + unload check).
- `scripts/player.gd` — `CharacterBody3D` on-foot controller:
  WASD/arrows + mouse look (click captures, Esc releases), Shift sprint,
  Space jump; touch: left-half drag = move joystick, right-half drag = look.
- `runtime_world/` — **gitignored** copied test region (see below). Never
  commit exported GLBs.

## Coordinate contract (summary)

Godot X = east, Y = elevation (m), Z = south (north is −Z); origin =
projected (0,0) of `RD_GreaterHarare_TM_v1`; 1 unit = 1 m; chunks are
1800 m squares aligned to that grid. Full definition:
`docs/RUNTIME_EXPORT_FORMAT.md`.

## Desktop run (from repo root, after building canonical data + export)

```bash
bash scripts/run_all.sh --bundle              # canonical GIS products (or your existing derived/ tree)
python3 scripts/export_runtime_world.py       # full-AOI export -> artifacts/runtime_world/
python3 scripts/verify_runtime_export.py --root . --manifest artifacts/runtime_world/runtime-manifest.json
python3 scripts/prepare_godot_world.py --centre-spawn central_harare --radius 2 --extra-spawn goromonzi_eastern_corridor --extra-radius 1
godot --headless --path godot --import        # import subset GLBs (Godot 4.7 binary named `godot`)
godot --path godot                            # play: click captures mouse; 1-4 teleport spawns
```

Headless autotest (loads chunks, walks east across ≥2 boundaries,
teleports to Goromonzi, checks unload + grounding, exits non-zero on
failure):

```bash
godot --headless --path godot -- --autotest
# larger/smaller neighbourhood: append --radius=2 ; disable building collision: --no-building-collision
```

User args go after `--`: `--spawn=central_harare|chitungwiza|goromonzi_eastern_corridor|norton_western_corridor`.

## Android debug APK

Prerequisites: Godot 4.7 export templates installed (Editor → Manage
Export Templates), JDK 17, and the Android SDK (set
`export/android/android_sdk_path` and `export/android/jdk_path` in
Editor Settings → Export → Android, or `ANDROID_SDK_ROOT`/`JAVA_HOME`
for CLI exports; the debug keystore is generated locally by Godot or
`keytool` and is never committed). Then, with the test-region subset
prepared and imported as above:

```bash
godot --headless --path godot --export-debug "Android" godot/build/red-dust-debug.apk
```

`export_presets.cfg` (committed) defines the debug preset
(`org.reddust.harare`, arm64-v8a, minSdk from the template); APKs are
gitignored (`*.apk`, `godot/build/`).

Built and verified in Ticket 008: Godot 4.7.stable templates, Android
SDK command-line tools with platform/build-tools 35, JDK 17 produced
`godot/build/red-dust-debug.apk` (66,647,833 bytes, SHA-256
`566d8c09b92d0d054f05fac6b44e3e5b51da769f87f11b9f43c4ab2d90ca4449`,
apksigner v2/v3 "Verifies", arm64 only). **No Android device was
attached to the runner** (`adb devices` empty): the APK has not been
installed/run on hardware, and phone FPS/memory/touch behaviour are
**not** claimed — see `docs/reports/RUNTIME_WORLD_BUILD_REPORT.md`.

## Notes / limitations

- Spawn points are settlement place points snapped to the nearest mapped
  road centreline (manifest `spawns[]`); keys 1–4 teleport between them.
- Building heights are synthetic placeholders (settings in the export
  manifest), not measured building heights.
- Terrain mesh sampling is 60 m (source SRTM nominally 30 m); the world
  is explorable, not street-accurate.
- The copied subset manifest in `godot/runtime_world/` is the subset
  manifest written by `prepare_godot_world.py`; the authoritative full
  export is `artifacts/runtime_world/`.
