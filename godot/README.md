# Red Dust — Greater Harare runtime harness (Godot 4.7, Ticket 008)

Minimal, real-time test harness around the chunked runtime-world export.
It is **not** a gameplay prototype: no cars, traffic, pedestrians,
missions, weapons, inventory or economy. Ticket 009 adds a
mobile-oriented multi-resolution renderer: terrain/buildings/roads
have deterministic LOD tiers, the runtime picks one tier per chunk by
camera distance, and building collision is precomputed boxes activated
only near the player (see `docs/reports/MOBILE_RENDERING_REPORT.md`).

## Layout

- `project.godot` — Godot **4.7**, GL Compatibility renderer (Android-safe).
- `scenes/main.tscn` — world root, directional light, first-person player.
- `scripts/main.gd` — chunk streamer with LOD selection (visual radius 2,
  ≤2 new loads/frame, threaded `ResourceLoader`, nearest/predicted-first
  priority), terrain `HeightMapShape3D` collision from `chunk.json`
  sidecars (independent of visual tier), **precomputed box collision**
  from `collision.json` activated only within 300 m of the player
  (staged ≤1000 shapes/frame; no trimesh collision), an extended
  diagnostic HUD (frame avg/p95/max over a 240-frame ring, loaded/
  loading/queued chunks, LOD tier counts, collision chunks/shapes,
  static memory, node count, last-frame draw-call estimate, latest/max
  load/instantiate/LOD-switch/collision durations, failures; draw-call
  and frame counters are labelled estimates in the HUD), debug teleports
  (keys 1–4), a `--autotest` mode (raycast terrain + building-box probes,
  tier/collision-radius assertions, boundary-crossing drives in central
  and eastern legs, teleport unload checks), and `--benchmark=` routes
  (`dense|open|longview|traversal`, `--benchmark-out=<path>` writes
  `rd-benchmark-v1` JSON; frame times are host process intervals —
  headless = dummy-renderer CPU only, Xvfb/llvmpipe = software GL).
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
godot --headless --path godot --export-debug "Android" /absolute/path/to/godot/build/red-dust-debug.apk
```

`export_presets.cfg` (committed) defines the debug preset
(`org.reddust.harare`, arm64-v8a, minSdk 24); APKs are
gitignored (`*.apk`, `godot/build/`).

The workflow verifies the built APK (package, ABI, `apksigner verify`,
SHA-256/size metadata) and uploads it as artifact
**`red-dust-android-debug-apk`** (90-day retention) — download that
artifact from the Actions run rather than building locally. The APK
contains only the prepared test-region subset (**52 of 961 chunks** in
the Ticket 009 build), not the complete AOI; the HUD shows the
export_id and subset size on screen.

Ticket 009 build (this runner): Godot 4.7.stable + templates, Android
SDK build-tools 35, JDK 17 → `godot/build/red-dust-debug.apk`
(204,121,719 bytes, SHA-256
`e72db1d7929f9fde04330912614d4c3f2fbb2a8a8b3aead93316c64447a38258`,
apksigner v2/v3 "Verifies", arm64 only). **No Android device was
attached** (`adb devices` empty): phone performance/touch are
**PENDING USER TEST** — exact install/verify/route procedure in
`docs/reports/MOBILE_RENDERING_REPORT.md` §8. Historical Ticket 008
APK details are in `docs/reports/RUNTIME_WORLD_BUILD_REPORT.md`.

Benchmarks (desktop, from repo root; the subset must include the route
spawns — see the prepare command in the top-level `README.md`):

```bash
godot --headless --path godot -- --benchmark=dense --benchmark-out=/tmp/dense.json
xvfb-run -a godot --path godot --resolution 1280x720 -- --benchmark=longview --benchmark-out=/tmp/longview.json
# routes: dense (central Harare) | open (Norton) | longview (80 m elevated) | traversal (eastward drive)
```

## Notes / limitations

- Spawn points are settlement place points snapped to the nearest mapped
  road centreline (manifest `spawns[]`); keys 1–4 teleport between them.
- Building heights are synthetic placeholders (settings in the export
  manifest), not measured building heights.
- Terrain near sampling is 60 m (source SRTM nominally 30 m; distant
  tiers 120 m/300 m); the world is explorable, not street-accurate.
- Building LOD2 uses bounding-box prisms (documented deviation);
  tier swaps can pop despite hysteresis + load-before-swap (no fade).
- Building collision boxes exist only within 300 m of the player
  (375 m deactivation); distant buildings are visual-only by design.
- The copied subset manifest in `godot/runtime_world/` is the subset
  manifest written by `prepare_godot_world.py`; the authoritative full
  export is `artifacts/runtime_world/`.
