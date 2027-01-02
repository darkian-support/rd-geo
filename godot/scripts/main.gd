extends Node3D
## Ticket 008 Godot runtime harness: streams exported chunks around the
## player (radius policy + per-frame budget), builds terrain collision
## from chunk sidecars before visuals arrive (so the player cannot fall
## through a loading chunk), and provides a diagnostic HUD.
##
## Coordinate contract (docs/RUNTIME_EXPORT_FORMAT.md):
##   Godot X = east, Y = elevation m, Z = south (north is -Z);
##   world origin = projected (0,0) of RD_GreaterHarare_TM_v1.
##   1 unit = 1 m. Chunk (cx,cy) covers projected
##   [cx*1800,(cx+1)*1800) x [cy*1800,(cy+1)*1800).

const CHUNK_M := 1800.0
const TERRAIN_STEP_M := 60.0
const TERRAIN_VERTS := 31
const DEFAULT_RADIUS := 1
const MAX_NEW_LOADS_PER_FRAME := 2
const UNLOAD_HYSTERESIS := 2  # unload when Chebyshev distance > radius + this
# Ticket 009 defaults (overridden by manifest settings.lod when present).
const DEFAULT_VISUAL_RADIUS := 2
const DEFAULT_COLLISION_RADIUS := 1
const DEFAULT_COLLISION_HYSTERESIS := 1
const DEFAULT_TIER0_MAX_M := 1800.0
const DEFAULT_TIER1_MAX_M := 3600.0
const DEFAULT_TIER_HYSTERESIS_M := 250.0

@onready var chunk_root: Node3D = $ChunkRoot
@onready var collision_root: Node3D = $CollisionRoot
@onready var player: CharacterBody3D = $Player

var export_root_res := "res://runtime_world"
var manifest: Dictionary = {}
var chunks_by_id := {}      # cid -> manifest entry
var chunks_by_grid := {}    # Vector2i -> cid
var loaded := {}            # cid -> {node: Node3D, tier: int}
var loading := {}           # cid -> {phase, paths, started_ms, tier}
var failed := {}            # cid -> retry_at_ms
var heights_cache := {}     # cid -> {rows: Array, bounds: Rect2-ish arrays}
var collision_bodies := {}  # cid -> StaticBody3D (terrain heightfield)
var building_collision_bodies := {}  # cid -> StaticBody3D (precomputed boxes)
var active_collision_shapes := {}  # cid -> {box_index: CollisionShape3D}
var queued_collision := {}  # cid -> {box_index: true} awaiting staged insertion
var collision_add_queue := []  # [{cid, idx, dist}] nearest-first shape insertions
var collision_activation_distance_m := 300.0
var collision_deactivation_distance_m := 375.0
var _collision_scan_pos := Vector3.INF
var _collision_scan_timer := 0.0
var collision_boxes_cache := {}      # cid -> Array of boxes (recent chunks only)
var metrics := {"chunk_loads_completed": 0, "chunk_loads_failed": 0,
		"peak_loaded_chunks": 0, "max_heightmap_build_ms": 0.0,
		"max_visual_instantiate_ms": 0.0, "max_building_collision_ms": 0.0,
		"latest_visual_load_ms": 0.0, "latest_instantiate_ms": 0.0,
		"max_lod_switch_ms": 0.0, "latest_lod_switch_ms": 0.0,
		"lod_switches": 0, "max_collision_activation_ms": 0.0,
		"latest_collision_activation_ms": 0.0, "collision_activations": 0,
		"max_collision_parse_ms": 0.0, "max_collision_scan_ms": 0.0,
		"peak_active_collision_shapes": 0}
var radius := DEFAULT_RADIUS
var visual_radius := DEFAULT_VISUAL_RADIUS
var collision_radius := DEFAULT_COLLISION_RADIUS
var collision_hysteresis := DEFAULT_COLLISION_HYSTERESIS
var tier0_max_m := DEFAULT_TIER0_MAX_M
var tier1_max_m := DEFAULT_TIER1_MAX_M
var tier_hysteresis_m := DEFAULT_TIER_HYSTERESIS_M
var has_lods := false
var _unit_box_shape: BoxShape3D = null
var _frame_ring_ms: Array = []
var build_building_collision := true
var autotest := false
var benchmark_name := ""
var benchmark_out := ""
var benchmark_sampling := false
var benchmark_frames_ms: Array = []
var benchmark_started_ms := 0
var screenshot_path := ""
var screenshot_only := false
var spawn_name := "central_harare"
var _hud: Label
var _hud_timer := 0.0
var _initial_spawn_done := false


func _ready() -> void:
	_parse_user_args()
	if not _load_manifest():
		_show_fatal("runtime manifest not found (see godot/README.md: run "
				+ "scripts/prepare_godot_world.py first)")
		get_tree().quit(2)
		return
	var settings := manifest.get("settings", {}) as Dictionary
	var streaming := settings.get("streaming", {}) as Dictionary
	if streaming.has("chunk_load_radius"):
		radius = int(streaming["chunk_load_radius"])
	var lod_cfg := settings.get("lod", {}) as Dictionary
	visual_radius = int(lod_cfg.get("visual_radius_chunks", radius))
	collision_radius = int(lod_cfg.get("collision_chunk_radius", DEFAULT_COLLISION_RADIUS))
	collision_hysteresis = int(lod_cfg.get("collision_hysteresis_chunks", DEFAULT_COLLISION_HYSTERESIS))
	collision_activation_distance_m = float(lod_cfg.get("collision_activation_distance_m", 300.0))
	collision_deactivation_distance_m = float(lod_cfg.get("collision_deactivation_distance_m", 375.0))
	var tiers_m := lod_cfg.get("distance_tiers_m", {}) as Dictionary
	tier0_max_m = float(tiers_m.get("lod0_max_m", DEFAULT_TIER0_MAX_M))
	tier1_max_m = float(tiers_m.get("lod1_max_m", DEFAULT_TIER1_MAX_M))
	tier_hysteresis_m = float(tiers_m.get("hysteresis_m", DEFAULT_TIER_HYSTERESIS_M))
	# CLI --radius keeps its Ticket 008 meaning for v1 manifests; with
	# LOD manifests it overrides the visual (not collision) radius.
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--radius="):
			visual_radius = radius
	for ch in manifest.get("chunks", []):
		var cid := str(ch["chunk_id"])
		chunks_by_id[cid] = ch
		var g: Array = ch["chunk_grid"]
		chunks_by_grid[Vector2i(int(g[0]), int(g[1]))] = cid
		var first_assets := (ch.get("assets", {}) as Dictionary)
		if not has_lods and first_assets.has("terrain_lod1") and first_assets.has("buildings_lod2"):
			has_lods = true
	print("[runtime] schema=", manifest.get("schema_version", "?"), " has_lods=", has_lods,
		" visual_radius=", visual_radius, " collision_radius=", collision_radius)
	player.collision_mask = 3  # terrain layer 1 + building-box layer 2
	_build_hud()
	_initial_spawn_done = _teleport_to_spawn(spawn_name)
	if not _initial_spawn_done:
		_show_fatal("spawn chunk not present in this export subset: " + spawn_name)
		get_tree().quit(2)
		return
	if autotest:
		_run_autotest()
	elif not benchmark_name.is_empty():
		_run_benchmark()


func _parse_user_args() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg == "--autotest":
			autotest = true
		elif arg.begins_with("--spawn="):
			spawn_name = arg.trim_prefix("--spawn=")
		elif arg.begins_with("--radius="):
			radius = maxi(0, int(arg.trim_prefix("--radius=")))
		elif arg.begins_with("--no-building-collision"):
			build_building_collision = false
		elif arg.begins_with("--screenshot="):
			screenshot_path = arg.trim_prefix("--screenshot=")
		elif arg == "--screenshot-only":
			screenshot_only = true
		elif arg.begins_with("--export-root="):
			export_root_res = arg.trim_prefix("--export-root=")
		elif arg.begins_with("--benchmark="):
			benchmark_name = arg.trim_prefix("--benchmark=")
		elif arg.begins_with("--benchmark-out="):
			benchmark_out = arg.trim_prefix("--benchmark-out=")


func _load_manifest() -> bool:
	var path := export_root_res + "/runtime-manifest.json"
	if not FileAccess.file_exists(path):
		push_error("manifest not found at " + path)
		return false
	var text := FileAccess.get_file_as_string(path)
	var parsed = JSON.parse_string(text)
	if not (parsed is Dictionary):
		push_error("manifest JSON parse failed")
		return false
	manifest = parsed
	print("[runtime] loaded manifest export_id=", manifest.get("export_id", "?"),
		" chunks=", (manifest.get("chunks", []) as Array).size(),
		" contract=", (manifest.get("contract", {}) as Dictionary).get("contract_version", "?"))
	return true


func _build_hud() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	_hud = Label.new()
	_hud.position = Vector2(12, 10)
	_hud.add_theme_font_size_override("font_size", 15)
	_hud.add_theme_color_override("font_color", Color(1, 1, 1, 0.92))
	_hud.add_theme_color_override("font_shadow_color", Color(0, 0, 0, 0.65))
	layer.add_child(_hud)
	var help := Label.new()
	help.position = Vector2(12, 340)
	help.add_theme_font_size_override("font_size", 13)
	help.add_theme_color_override("font_color", Color(1, 1, 1, 0.75))
	help.add_theme_color_override("font_shadow_color", Color(0, 0, 0, 0.65))
	help.text = "WASD + mouse (click to capture) - Shift sprint - Space jump\n"
	help.text += "Touch: left drag move, right drag look - Keys 1-4: teleport spawns"
	layer.add_child(help)


func _show_fatal(msg: String) -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var lab := Label.new()
	lab.text = "RUNTIME WORLD ERROR\n" + msg
	lab.position = Vector2(24, 24)
	layer.add_child(lab)
	push_error(msg)


static func chunk_id(cx: int, cy: int) -> String:
	return "chunk_x%d_y%d" % [cx, cy]


func grid_of_godot_world(p: Vector3) -> Vector2i:
	# Godot (x=east, z=south) -> projected (east=x, north=-z)
	return Vector2i(floori(p.x / CHUNK_M), floori(-p.z / CHUNK_M))


func chunk_of_spawn(name: String) -> String:
	for s in manifest.get("spawns", []):
		if str(s.get("name", "")) == name:
			return str(s.get("chunk_id", ""))
	return ""


func _teleport_to_spawn(name: String) -> bool:
	for s in manifest.get("spawns", []):
		if str(s.get("name", "")) != name:
			continue
		var gw: Array = s.get("godot_world_m", [])
		if gw.size() != 3:
			return false
		var target := Vector3(float(gw[0]), float(gw[1]), float(gw[2]))
		# Ensure the spawn chunk's heightfield exists before placing the
		# player, so the first frames cannot fall. A spawn whose chunk is
		# not in this export subset is a hard failure, never a fall.
		var gc := grid_of_godot_world(target)
		var cid := chunk_id(gc.x, gc.y)
		if not chunks_by_id.has(cid):
			push_warning("[runtime] spawn " + name + " chunk " + cid + " not in this export subset")
			return false
		_ensure_chunk_data(cid)
		player.global_position = target + Vector3(0, 2.0, 0)
		player.velocity = Vector3.ZERO
		player.set_look_yaw_pitch(0.0, 0.0)  # face north (-Z)
		print("[runtime] spawn ", name, " at ", target, " chunk ", cid,
			" terrain_y=", height_at_godot(target.x, target.z))
		return true
	return false


func height_at_godot(gx: float, gz: float):
	# projected east = gx, north = -gz (world origin at projected 0,0)
	var px := gx
	var py := -gz
	var gc := Vector2i(floori(px / CHUNK_M), floori(py / CHUNK_M))
	var cid := chunk_id(gc.x, gc.y)
	if not heights_cache.has(cid):
		return null
	var data: Dictionary = heights_cache[cid]
	var rows: Array = data["rows"]  # south -> north, each west -> east
	var minx := float(data["minx"]); var miny := float(data["miny"])
	var fx := clampf((px - minx) / TERRAIN_STEP_M, 0.0, float(TERRAIN_VERTS - 1))
	var fy := clampf((py - miny) / TERRAIN_STEP_M, 0.0, float(TERRAIN_VERTS - 1))
	var c0 := mini(int(floor(fx)), TERRAIN_VERTS - 2)
	var r0 := mini(int(floor(fy)), TERRAIN_VERTS - 2)
	var tx := fx - float(c0); var ty := fy - float(r0)
	var row0: Array = rows[r0]; var row1: Array = rows[r0 + 1]
	var v00 := float(row0[c0]); var v10 := float(row0[c0 + 1])
	var v01 := float(row1[c0]); var v11 := float(row1[c0 + 1])
	return v00 * (1 - tx) * (1 - ty) + v10 * tx * (1 - ty) + v01 * (1 - tx) * ty + v11 * tx * ty


func _desired_chunks() -> Array:
	## Visual (LOD) neighbourhood: Chebyshev `visual_radius` by default.
	var gc := grid_of_godot_world(player.global_position)
	var out := []
	for dx in range(-visual_radius, visual_radius + 1):
		for dy in range(-visual_radius, visual_radius + 1):
			var key := Vector2i(gc.x + dx, gc.y + dy)
			if chunks_by_grid.has(key):
				out.append(str(chunks_by_grid[key]))
	return out


func _desired_collision_chunks() -> Array:
	## Gameplay collision neighbourhood: independent of visual tier,
	## Chebyshev `collision_radius` around the player's chunk.
	var gc := grid_of_godot_world(player.global_position)
	var out := []
	for dx in range(-collision_radius, collision_radius + 1):
		for dy in range(-collision_radius, collision_radius + 1):
			var key := Vector2i(gc.x + dx, gc.y + dy)
			if chunks_by_grid.has(key):
				out.append(str(chunks_by_grid[key]))
	return out


func _chunk_centre_godot(cid: String) -> Vector3:
	var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
	return Vector3(float(g[0]) * CHUNK_M + CHUNK_M * 0.5, 0.0,
			-(float(g[1]) * CHUNK_M + CHUNK_M * 0.5))


func _camera_pos() -> Vector3:
	var cam := player.get_node_or_null("Head/Camera3D") as Node3D
	if cam != null:
		return cam.global_position
	return player.global_position


func tier_for_distance(d: float, current_tier: int) -> int:
	## Pure tier policy (unit-visible via autotest): raw tier from
	## distance, transitions only beyond threshold +/- hysteresis so
	## a chunk straddling a threshold does not thrash every frame.
	var raw := 0 if d <= tier0_max_m else (1 if d <= tier1_max_m else 2)
	if not has_lods:
		return 0
	if current_tier < 0:
		return raw
	if raw == current_tier:
		return current_tier
	if raw > current_tier:
		var limit := tier0_max_m if current_tier == 0 else tier1_max_m
		return raw if d > limit + tier_hysteresis_m else current_tier
	var limit2 := tier0_max_m if raw == 0 else tier1_max_m
	return raw if d < limit2 - tier_hysteresis_m else current_tier


func _desired_tier(cid: String, current_tier: int) -> int:
	if not has_lods:
		return 0
	var d := Vector2(_camera_pos().x - _chunk_centre_godot(cid).x,
			_camera_pos().z - _chunk_centre_godot(cid).z).length()
	return tier_for_distance(d, current_tier)


func _asset_name(kind: String, tier: int) -> String:
	if not has_lods:
		return kind
	match kind:
		"terrain":
			return ["terrain", "terrain_lod1", "terrain_lod2"][tier]
		"roads":
			return "roads_lod1" if tier >= 2 else "roads"
		"buildings":
			return ["buildings", "buildings_lod1", "buildings_lod2"][tier]
	return kind


func _lod_tier_counts() -> Dictionary:
	var counts := {"lod0": 0, "lod1": 0, "lod2": 0}
	for cid in loaded.keys():
		var t := int((loaded[cid] as Dictionary).get("tier", 0))
		counts["lod%d" % clampi(t, 0, 2)] = int(counts["lod%d" % clampi(t, 0, 2)]) + 1
	return counts


func _ensure_chunk_data(cid: String) -> bool:
	## Load chunk.json sidecar (heights) and build terrain collision
	## immediately. Returns false on failure (recorded for retry).
	if heights_cache.has(cid):
		return true
	var entry: Dictionary = chunks_by_id.get(cid, {})
	var assets: Dictionary = entry.get("assets", {})
	var chunk_asset: Dictionary = assets.get("chunk", {})
	var path := str(chunk_asset.get("path", ""))
	if path.is_empty():
		return false
	var full := export_root_res + "/" + path
	if not FileAccess.file_exists(full):
		_record_failure(cid, "chunk.json missing: " + full)
		return false
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(full))
	if not (parsed is Dictionary):
		_record_failure(cid, "chunk.json parse failed: " + full)
		return false
	var t0 := Time.get_ticks_msec()
	var terr: Dictionary = parsed.get("terrain", {})
	var rows: Array = terr.get("heights_m", [])
	if rows.size() != TERRAIN_VERTS:
		_record_failure(cid, "chunk.json heights rows=%d expected %d" % [rows.size(), TERRAIN_VERTS])
		return false
	var gridmeta: Dictionary = terr.get("terrain_grid", {})
	var sw: Array = gridmeta.get("southwest_projected", [0.0, 0.0])
	heights_cache[cid] = {"rows": rows, "minx": float(sw[0]), "miny": float(sw[1])}
	_build_heightmap_collision(cid, rows)
	var dt := float(Time.get_ticks_msec() - t0)
	metrics["max_heightmap_build_ms"] = maxf(float(metrics["max_heightmap_build_ms"]), dt)
	return true


func _build_heightmap_collision(cid: String, rows: Array) -> void:
	if collision_bodies.has(cid):
		return
	var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
	var cx := int(g[0]); var cy := int(g[1])
	var body := StaticBody3D.new()
	body.name = "TerrainCollision_" + cid
	# Centre of the chunk in Godot world coordinates.
	body.position = Vector3(float(cx) * CHUNK_M + CHUNK_M * 0.5, 0.0,
			-(float(cy) * CHUNK_M + CHUNK_M * 0.5))
	var shape := HeightMapShape3D.new()
	shape.map_width = TERRAIN_VERTS
	shape.map_depth = TERRAIN_VERTS
	var data := PackedFloat32Array()
	data.resize(TERRAIN_VERTS * TERRAIN_VERTS)
	# HeightMapShape3D: point spacing is 1 unit, centred on the body;
	# row 0 lies at -Z (north), columns run west->east (+X), data is
	# row-major (depth-major). Sidecar rows run south->north, so the
	# depth row d takes sidecar row (TERRAIN_VERTS-1-d). The body is
	# scaled x60 in X/Z (unit Y) to spread the 31x31 samples over the
	# 1800 m chunk; heights themselves stay in metres.
	for d in range(TERRAIN_VERTS):
		var src_row: Array = rows[TERRAIN_VERTS - 1 - d]
		for c in range(TERRAIN_VERTS):
			data[d * TERRAIN_VERTS + c] = float(src_row[c])
	shape.map_data = data
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.scale = Vector3(TERRAIN_STEP_M, 1.0, TERRAIN_STEP_M)
	body.add_child(cs)
	collision_root.add_child(body)
	collision_bodies[cid] = body


func _parse_collision_boxes(cid: String) -> Array:
	## Parse precomputed collision.json boxes for a chunk (cached).
	## Returns [] when the chunk has no collision asset (v1 exports).
	if collision_boxes_cache.has(cid):
		return collision_boxes_cache[cid]
	var entry: Dictionary = chunks_by_id.get(cid, {})
	var assets: Dictionary = entry.get("assets", {})
	var casset: Dictionary = assets.get("collision", {})
	var path := str(casset.get("path", ""))
	if path.is_empty():
		return []
	var full := export_root_res + "/" + path
	if not FileAccess.file_exists(full):
		_record_failure(cid, "collision.json missing: " + full)
		return []
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(full))
	if not (parsed is Dictionary):
		_record_failure(cid, "collision.json parse failed: " + full)
		return []
	var boxes: Array = parsed.get("boxes", [])
	collision_boxes_cache[cid] = boxes
	return boxes


const COLLISION_SHAPES_PER_FRAME := 1000


func _ensure_collision_body(cid: String) -> StaticBody3D:
	if building_collision_bodies.has(cid):
		return building_collision_bodies[cid]
	if _unit_box_shape == null:
		_unit_box_shape = BoxShape3D.new()
		_unit_box_shape.size = Vector3.ONE
	var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
	var body := StaticBody3D.new()
	body.name = "BuildingCollision_" + cid
	# Layer 2: the player mask includes it; terrain probes mask layer
	# 1 only, so heightfield raycasts are never shadowed by boxes.
	body.collision_layer = 2
	body.collision_mask = 0
	body.position = Vector3(float(g[0]) * CHUNK_M, 0.0, -(float(g[1]) * CHUNK_M))
	collision_root.add_child(body)
	building_collision_bodies[cid] = body
	active_collision_shapes[cid] = {}
	queued_collision[cid] = {}
	return body


func _box_centre_world(cid: String, bx: Array) -> Vector3:
	var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
	return Vector3(float(g[0]) * CHUNK_M + (float(bx[0]) + float(bx[3])) * 0.5, 0.0,
			-(float(g[1]) * CHUNK_M) + (float(bx[2]) + float(bx[5])) * 0.5)


func _total_active_collision_shapes() -> int:
	var n := 0
	for cid in active_collision_shapes.keys():
		n += (active_collision_shapes[cid] as Dictionary).size()
	return n


func _collision_scan() -> void:
	## Metre-radius activation (Ticket 009): only boxes whose centre
	## is within collision_activation_distance_m of the player get a
	## physics shape; shapes beyond the deactivation distance are
	## freed. Independent of visual tier. Chunk bodies exist for the
	## whole collision-chunk radius so data is ready ahead of need;
	## measured dense-chunk shape counts stay in the hundreds, not
	## the ~20k nodes a whole-chunk activation produced.
	if not build_building_collision:
		return
	var t0 := Time.get_ticks_msec()
	var ppos := player.global_position
	var act2 := collision_activation_distance_m * collision_activation_distance_m
	var deact2 := collision_deactivation_distance_m * collision_deactivation_distance_m
	var additions := []
	for cid in _desired_collision_chunks():
		_ensure_collision_body(cid)
		var boxes := _parse_collision_boxes(cid)
		var active: Dictionary = active_collision_shapes[cid]
		var queued: Dictionary = queued_collision[cid]
		var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
		var ox := float(g[0]) * CHUNK_M
		var oz := -(float(g[1]) * CHUNK_M)
		# removals beyond deactivation distance (inlined centre math)
		for idx in active.keys():
			var bx: Array = boxes[int(idx)]
			var dx := ox + (float(bx[0]) + float(bx[3])) * 0.5 - ppos.x
			var dz := oz + (float(bx[2]) + float(bx[5])) * 0.5 - ppos.z
			if dx * dx + dz * dz > deact2:
				var node: Node = active[idx]
				node.get_parent().remove_child(node)
				node.free()
				active.erase(idx)
		# Chunk AABB early reject: no box can be within activation
		# distance (plus a generous box-extent margin).
		var ndx := 0.0
		if ppos.x < ox:
			ndx = ox - ppos.x
		elif ppos.x > ox + CHUNK_M:
			ndx = ppos.x - (ox + CHUNK_M)
		var ndz := 0.0
		if ppos.z > oz:
			ndz = ppos.z - oz
		elif ppos.z < oz - CHUNK_M:
			ndz = (oz - CHUNK_M) - ppos.z
		var reach := collision_activation_distance_m + 100.0
		if ndx * ndx + ndz * ndz > reach * reach:
			continue
		for i in range(boxes.size()):
			if active.has(i) or queued.has(i):
				continue
			var bx2: Array = boxes[i]
			var dx2 := ox + (float(bx2[0]) + float(bx2[3])) * 0.5 - ppos.x
			var dz2 := oz + (float(bx2[2]) + float(bx2[5])) * 0.5 - ppos.z
			var d2 := dx2 * dx2 + dz2 * dz2
			if d2 <= act2:
				additions.append({"cid": cid, "idx": i, "dist2": d2})
	additions.sort_custom(func(a, b) -> bool: return float(a["dist2"]) < float(b["dist2"]))
	for a in additions:
		var cid2 := str(a["cid"])
		(queued_collision[cid2] as Dictionary)[int(a["idx"])] = true
		collision_add_queue.append(a)
	_collision_scan_pos = ppos
	var dt := float(Time.get_ticks_msec() - t0)
	metrics["max_collision_scan_ms"] = maxf(float(metrics["max_collision_scan_ms"]), dt)
	if not additions.is_empty():
		metrics["collision_activations"] = int(metrics["collision_activations"]) + 1


func _pump_collision_queue() -> void:
	## Budgeted shape insertion (nearest first): at most
	## COLLISION_SHAPES_PER_FRAME new CollisionShape3D nodes/frame.
	if collision_add_queue.is_empty():
		return
	var t0 := Time.get_ticks_msec()
	var added := 0
	while added < COLLISION_SHAPES_PER_FRAME and not collision_add_queue.is_empty():
		var item: Dictionary = collision_add_queue.pop_front()
		var cid := str(item["cid"])
		var idx := int(item["idx"])
		if not queued_collision.has(cid) or not (queued_collision[cid] as Dictionary).has(idx):
			continue
		(queued_collision[cid] as Dictionary).erase(idx)
		if not building_collision_bodies.has(cid):
			continue
		var bx: Array = _parse_collision_boxes(cid)[idx]
		var w := float(bx[3]) - float(bx[0])
		var h := float(bx[4]) - float(bx[1])
		var d := float(bx[5]) - float(bx[2])
		if w <= 0.0 or h <= 0.0 or d <= 0.0:
			continue
		var cs := CollisionShape3D.new()
		cs.shape = _unit_box_shape
		cs.position = Vector3((float(bx[0]) + float(bx[3])) * 0.5,
				(float(bx[1]) + float(bx[4])) * 0.5,
				(float(bx[2]) + float(bx[5])) * 0.5)
		cs.scale = Vector3(w, h, d)
		(building_collision_bodies[cid] as Node3D).add_child(cs)
		(active_collision_shapes[cid] as Dictionary)[idx] = cs
		added += 1
	var dt := float(Time.get_ticks_msec() - t0)
	metrics["latest_collision_activation_ms"] = dt
	metrics["max_collision_activation_ms"] = maxf(float(metrics["max_collision_activation_ms"]), dt)
	metrics["peak_active_collision_shapes"] = maxi(int(metrics["peak_active_collision_shapes"]), _total_active_collision_shapes())


func _deactivate_building_collision(cid: String) -> void:
	queued_collision.erase(cid)
	active_collision_shapes.erase(cid)
	if building_collision_bodies.has(cid):
		(building_collision_bodies[cid] as Node).queue_free()
		building_collision_bodies.erase(cid)


func _record_failure(cid: String, why: String) -> void:
	metrics["chunk_loads_failed"] = int(metrics["chunk_loads_failed"]) + 1
	failed[cid] = Time.get_ticks_msec() + 5000
	push_warning("[runtime] chunk " + cid + " failed: " + why + " (retry in 5s)")


func _start_visual_load(cid: String, tier: int) -> void:
	## Start a threaded load of exactly one tier's assets for a chunk.
	## For a tier switch the current tier stays visible until the new
	## tier is ready (no hole); the old node is freed at swap time.
	if loading.has(cid):
		return
	if failed.has(cid) and int(failed[cid]) > Time.get_ticks_msec():
		return
	var entry: Dictionary = chunks_by_id[cid]
	var assets: Dictionary = entry.get("assets", {})
	var paths := {}
	for kind in ["terrain", "roads", "buildings"]:
		var a: Dictionary = assets.get(_asset_name(kind, tier), {})
		var rel := str(a.get("path", ""))
		if rel.is_empty():
			continue
		var full := export_root_res + "/" + rel
		if not ResourceLoader.exists(full):
			_record_failure(cid, "resource missing (not imported?): " + full)
			return
		paths[kind] = full
	loading[cid] = {"paths": paths, "started_ms": Time.get_ticks_msec(),
		"requested": {}, "tier": tier}
	for kind in paths.keys():
		var err := ResourceLoader.load_threaded_request(paths[kind], "PackedScene")
		if err != OK:
			_record_failure(cid, "threaded load request failed for " + paths[kind])
			loading.erase(cid)
			return
		(loading[cid]["requested"] as Dictionary)[kind] = true


func _poll_loading() -> void:
	for cid in loading.keys():
		var rec: Dictionary = loading[cid]
		var paths: Dictionary = rec["paths"]
		var ready := true
		for kind in paths.keys():
			var status := ResourceLoader.load_threaded_get_status(paths[kind])
			if status == ResourceLoader.THREAD_LOAD_FAILED:
				_record_failure(cid, "threaded load FAILED for " + paths[kind])
				loading.erase(cid)
				ready = false
				break
			elif status != ResourceLoader.THREAD_LOAD_LOADED:
				ready = false
		if not ready:
			continue
		var t0 := Time.get_ticks_msec()
		var entry: Dictionary = chunks_by_id[cid]
		var g: Array = entry["chunk_grid"]
		var node := Node3D.new()
		node.name = cid
		node.position = Vector3(float(g[0]) * CHUNK_M, 0.0, -(float(g[1]) * CHUNK_M))
		var ok_all := true
		for kind in ["terrain", "roads", "buildings"]:
			if not paths.has(kind):
				continue
			var res = ResourceLoader.load_threaded_get(paths[kind])
			if res == null:
				_record_failure(cid, "load_threaded_get null for " + paths[kind])
				ok_all = false
				break
			var inst = (res as PackedScene).instantiate()
			inst.name = kind
			node.add_child(inst)
		var idt := float(Time.get_ticks_msec() - t0)
		metrics["max_visual_instantiate_ms"] = maxf(float(metrics["max_visual_instantiate_ms"]), idt)
		metrics["latest_instantiate_ms"] = idt
		metrics["latest_visual_load_ms"] = float(Time.get_ticks_msec() - int(rec["started_ms"]))
		loading.erase(cid)
		failed.erase(cid)
		if ok_all:
			var tier := int(rec.get("tier", 0))
			var old: Dictionary = loaded.get(cid, {})
			var swap_t0 := Time.get_ticks_msec()
			chunk_root.add_child(node)
			loaded[cid] = {"node": node, "tier": tier}
			if not old.is_empty():
				# Tier switch: old tier freed only now that the new
				# tier is instantiated (momentary overlap during the
				# swap frame; no persistent double residency).
				var old_node: Node = old.get("node", null)
				if old_node != null:
					chunk_root.remove_child(old_node)
					old_node.free()
				var sdt := float(Time.get_ticks_msec() - swap_t0)
				metrics["latest_lod_switch_ms"] = sdt
				metrics["max_lod_switch_ms"] = maxf(float(metrics["max_lod_switch_ms"]), sdt)
				metrics["lod_switches"] = int(metrics["lod_switches"]) + 1
				print("[runtime] LOD switch ", cid, " -> tier ", tier, " (", sdt, "ms)")
			metrics["chunk_loads_completed"] = int(metrics["chunk_loads_completed"]) + 1
			metrics["peak_loaded_chunks"] = maxi(int(metrics["peak_loaded_chunks"]), loaded.size())
			print("[runtime] loaded ", cid, " tier=", tier, " (", loaded.size(), " loaded, instantiate ",
				idt, "ms, total ", Time.get_ticks_msec() - int(rec["started_ms"]), "ms)")


func _cheb(cid: String, gc: Vector2i) -> int:
	var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
	return maxi(absi(int(g[0]) - gc.x), absi(int(g[1]) - gc.y))


func _unload_far_chunks(desired: Array) -> void:
	var gc := grid_of_godot_world(player.global_position)
	for cid in loaded.keys():
		if _cheb(cid, gc) > visual_radius + 1:
			_unload_chunk(cid)
	for cid in collision_bodies.keys():
		if _cheb(cid, gc) > collision_radius + collision_hysteresis + 1:
			(collision_bodies[cid] as Node).queue_free()
			collision_bodies.erase(cid)
	for cid in building_collision_bodies.keys():
		if _cheb(cid, gc) > collision_radius + collision_hysteresis:
			_deactivate_building_collision(cid)
	for cid in heights_cache.keys():
		if _cheb(cid, gc) > collision_radius + collision_hysteresis + 2:
			heights_cache.erase(cid)
			collision_boxes_cache.erase(cid)


func _unload_chunk(cid: String) -> void:
	if loaded.has(cid):
		var node: Node = (loaded[cid] as Dictionary).get("node", null)
		if node != null:
			node.queue_free()
		loaded.erase(cid)
		print("[runtime] unloaded ", cid, " (", loaded.size(), " loaded)")


func _process(_delta: float) -> void:
	if manifest.is_empty():
		return
	if benchmark_sampling:
		# Process-frame wall interval (ms). Honest scope: this measures
		# main-loop frame pacing on the host that ran it. Headless runs
		# use the dummy renderer (CPU/logic only); windowed runs under
		# llvmpipe measure software GL, never a physical GPU/phone.
		benchmark_frames_ms.append(_delta * 1000.0)
	_frame_ring_ms.append(_delta * 1000.0)
	if _frame_ring_ms.size() > 240:
		_frame_ring_ms.pop_front()
	var desired := _desired_chunks()
	var collision_desired := _desired_collision_chunks()
	var gc := grid_of_godot_world(player.global_position)
	# 1) Terrain data/collision first, nearest chunks first, budgeted
	#    to 2 new sidecar builds per frame (player chunk via teleport
	#    is already ensured synchronously).
	var col_sorted := collision_desired.duplicate()
	col_sorted.sort_custom(func(a, b) -> bool: return _cheb(a, gc) < _cheb(b, gc))
	var built := 0
	for cid in col_sorted:
		if not heights_cache.has(cid) and built < 2:
			if _ensure_chunk_data(cid):
				built += 1
	# 2) Visual tasks (fresh loads + tier switches), prioritised by
	#    tier then distance from the predicted camera position
	#    (player position + horizontal velocity * 2 s), so the area
	#    being moved into is prepared first. Budgeted per frame.
	var predicted := player.global_position + Vector3(player.velocity.x, 0.0, player.velocity.z) * 2.0
	var tasks := []
	for cid in desired:
		if loading.has(cid):
			continue
		var cur_tier := -1
		if loaded.has(cid):
			cur_tier = int((loaded[cid] as Dictionary).get("tier", 0))
			if _desired_tier(cid, cur_tier) == cur_tier:
				continue
		# Visual GLBs are self-contained: ring-2 chunks load visuals
		# without a terrain sidecar (terrain collision is only built
		# inside the collision radius, step 1 above).
		var want := _desired_tier(cid, cur_tier)
		var centre := _chunk_centre_godot(cid)
		var dist := Vector2(predicted.x - centre.x, predicted.z - centre.z).length()
		tasks.append({"cid": cid, "tier": want, "dist": dist})
	tasks.sort_custom(func(a, b) -> bool:
		if int(a["tier"]) != int(b["tier"]):
			return int(a["tier"]) < int(b["tier"])
		return float(a["dist"]) < float(b["dist"]))
	var started := 0
	for t in tasks:
		if started >= MAX_NEW_LOADS_PER_FRAME:
			break
		_start_visual_load(str(t["cid"]), int(t["tier"]))
		started += 1
	_poll_loading()
	_unload_far_chunks(desired)
	# 3) Building collision: metre-radius scan (when the player has
	#    moved >25 m since the last scan, or every 2 s) enqueues
	#    nearby boxes; insertion is pumped budgeted per frame.
	#    Visual tier never triggers this.
	if build_building_collision:
		_collision_scan_timer += _delta
		var moved_since_scan := 999999.0
		if _collision_scan_pos != Vector3.INF:
			moved_since_scan = Vector2(player.global_position.x - _collision_scan_pos.x,
					player.global_position.z - _collision_scan_pos.z).length()
		if moved_since_scan > 25.0 or _collision_scan_timer > 2.0:
			_collision_scan_timer = 0.0
			_collision_scan()
		_pump_collision_queue()
	_hud_timer += _delta
	if _hud_timer >= 0.25 and _hud:
		_hud_timer = 0.0
		_update_hud()


func _unhandled_input(event: InputEvent) -> void:
	if autotest:
		return
	if event is InputEventKey:
		var kb := event as InputEventKey
		if kb.pressed and not kb.echo:
			var names := ["central_harare", "chitungwiza", "goromonzi_eastern_corridor", "norton_western_corridor"]
			var idx := -1
			match kb.keycode:
				KEY_1: idx = 0
				KEY_2: idx = 1
				KEY_3: idx = 2
				KEY_4: idx = 3
			if idx >= 0 and idx < names.size():
				if not _teleport_to_spawn(names[idx]):
					push_warning("[runtime] spawn not in subset: " + names[idx])


func _update_hud() -> void:
	if _hud == null:
		return
	var gc := grid_of_godot_world(player.global_position)
	var cid := chunk_id(gc.x, gc.y)
	var th = height_at_godot(player.global_position.x, player.global_position.z)
	var tiers := _lod_tier_counts()
	var fstats := _bench_sorted_stats(_frame_ring_ms)
	var shapes_total := _total_active_collision_shapes()
	var queued := 0
	for c2 in _desired_chunks():
		if not loaded.has(c2) and not loading.has(c2):
			queued += 1
	var lines := []
	lines.append("Red Dust runtime (Ticket 009)  export %s  schema %s" % [
		str(manifest.get("export_id", "?")), str(manifest.get("schema_version", "?"))])
	var totals := manifest.get("totals", {}) as Dictionary
	if totals.has("full_export_chunks"):
		lines.append("APK test-region subset: %d of %d full-export chunks (see subset_note)" % [
			(manifest.get("chunks", []) as Array).size(), int(totals["full_export_chunks"])])
	lines.append("chunk %s  pos (%.0f, %.0f, %.0f)  terrain_y %s" % [cid,
		player.global_position.x, player.global_position.y, player.global_position.z,
		("%.1f" % float(th)) if th != null else "n/a"])
	lines.append("loaded %d  loading %d  queued %d  visual_r %d  FAILED %d" % [
		loaded.size(), loading.size(), queued, visual_radius, int(metrics["chunk_loads_failed"])])
	lines.append("LOD chunks: lod0 %d  lod1 %d  lod2 %d  (switches %d)" % [
		int(tiers["lod0"]), int(tiers["lod1"]), int(tiers["lod2"]), int(metrics["lod_switches"])])
	lines.append("collision chunks: terrain %d  buildings %d (%d box shapes)" % [
		collision_bodies.size(), building_collision_bodies.size(), shapes_total])
	lines.append("FPS %d  frame avg %.1f p95 %.1f max %.1f ms (240-frame ring)" % [
		Engine.get_frames_per_second(), float(fstats["avg_ms"]), float(fstats["p95_ms"]), float(fstats["max_ms"])])
	lines.append("static mem %.1f MB  nodes %d  draw_calls(last frame,approx) %d" % [
		Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0,
		get_tree().get_node_count(),
		int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))])
	lines.append("latest load %.0fms instantiate %.0fms lod-switch %.0fms collision %.0fms" % [
		float(metrics["latest_visual_load_ms"]), float(metrics["latest_instantiate_ms"]),
		float(metrics["latest_lod_switch_ms"]), float(metrics["latest_collision_activation_ms"])])
	lines.append("peak chunks %d  max instantiate %.0fms  max collision-act %.0fms" % [
		int(metrics["peak_loaded_chunks"]), float(metrics["max_visual_instantiate_ms"]),
		float(metrics["max_collision_activation_ms"])])
	lines.append("counters: draw calls/primitives are Godot last-frame estimates "
		+ "(0/unavailable headless); frame ms is host process time, not phone GPU")
	_hud.text = "\n".join(lines)


func _wait_until(cond: Callable, max_frames: int, label: String) -> bool:
	for i in range(max_frames):
		if cond.call():
			return true
		await get_tree().physics_frame
	var ok: bool = cond.call()
	if not ok:
		push_error("[autotest] timeout waiting for: " + label)
	return ok


func _raycast_down(x: float, z: float, mask: int = 1) -> float:
	var space := get_world_3d().direct_space_state
	var from := Vector3(x, float(height_at_godot(x, z) if height_at_godot(x, z) != null else 0.0) + 500.0, z)
	var to := Vector3(x, from.y - 2000.0, z)
	var query := PhysicsRayQueryParameters3D.create(from, to)
	query.collide_with_bodies = true
	query.collision_mask = mask
	var hit := space.intersect_ray(query)
	if hit.is_empty():
		return NAN
	return (hit["position"] as Vector3).y


func _bench_sorted_stats(values: Array) -> Dictionary:
	if values.is_empty():
		return {"count": 0, "avg_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
	var s := values.duplicate() as Array
	s.sort()
	var total := 0.0
	for v in s:
		total += float(v)
	var n := s.size()
	return {"count": n, "avg_ms": total / float(n),
		"p50_ms": float(s[n / 2]),
		"p95_ms": float(s[mini(n - 1, int(0.95 * float(n)))]),
		"max_ms": float(s[n - 1])}


func _bench_count_meshes(node: Node, acc: Dictionary) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh != null:
			acc["mesh_instances"] = int(acc["mesh_instances"]) + 1
			var sc := mi.mesh.get_surface_count()
			acc["surfaces"] = int(acc["surfaces"]) + sc
			for si in range(sc):
				var arrs: Array = mi.mesh.surface_get_arrays(si)
				if arrs.size() > Mesh.ARRAY_INDEX and arrs[Mesh.ARRAY_INDEX] != null:
					acc["triangles"] = int(acc["triangles"]) + (arrs[Mesh.ARRAY_INDEX] as Array).size() / 3
				elif arrs.size() > Mesh.ARRAY_VERTEX and arrs[Mesh.ARRAY_VERTEX] != null:
					acc["triangles"] = int(acc["triangles"]) + (arrs[Mesh.ARRAY_VERTEX] as Array).size() / 3
	for child in node.get_children():
		_bench_count_meshes(child, acc)


func _bench_snapshot() -> Dictionary:
	var meshes := {"mesh_instances": 0, "surfaces": 0, "triangles": 0}
	_bench_count_meshes(chunk_root, meshes)
	var mon := {}
	var mon_ids := {
		"MEMORY_STATIC": Performance.MEMORY_STATIC,
		"OBJECT_COUNT": Performance.OBJECT_COUNT,
		"OBJECT_NODE_COUNT": Performance.OBJECT_NODE_COUNT,
		"OBJECT_RESOURCE_COUNT": Performance.OBJECT_RESOURCE_COUNT,
		"RENDER_TOTAL_DRAW_CALLS_IN_FRAME": Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME,
		"RENDER_TOTAL_OBJECTS_IN_FRAME": Performance.RENDER_TOTAL_OBJECTS_IN_FRAME,
		"RENDER_TOTAL_PRIMITIVES_IN_FRAME": Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME,
	}
	for name in mon_ids.keys():
		mon[name] = Performance.get_monitor(int(mon_ids[name]))
	var shapes_total := _total_active_collision_shapes()
	return {"loaded_chunks": loaded.size(), "loading_chunks": loading.size(),
		"failed_chunks": failed.size(), "terrain_collision_chunks": collision_bodies.size(),
		"building_collision_chunks": building_collision_bodies.size(),
		"building_collision_shapes": shapes_total,
		"has_lods": has_lods, "lod_tier_chunk_counts": _lod_tier_counts(),
		"node_count": get_tree().get_node_count(), "meshes": meshes,
		"performance_monitors": mon, "metrics": metrics.duplicate(true)}


func _write_benchmark_json(result: Dictionary) -> String:
	var path := benchmark_out
	if path.is_empty():
		path = "user://benchmark_" + benchmark_name + ".json"
	elif not path.begins_with("/") and not path.begins_with("user://"):
		path = "user://" + path.get_file()
	var f := FileAccess.open(path, FileAccess.WRITE)
	if f == null:
		push_error("[benchmark] cannot open output " + path)
		return path
	f.store_string(JSON.stringify(result, "\t") + "\n")
	f.close()
	return path


func _start_bypass(st: Dictionary) -> void:
	st["bypass_count"] = int(st["bypass_count"]) + 1
	var c := int(st["bypass_count"])
	# Oscillation (dead-end alley) detection: if this stall is within
	# 15 m of the stall two detours ago, perpendicular detours are
	# bouncing between the same two faces. Back out west (the entry
	# direction), as a human player would, then detour from there.
	# The proven baseline route never repeats a stall two-back, so
	# its behaviour is unchanged there.
	var hist: Array = st.get("stall_hist", [])
	var pos := player.global_position
	var repeated := false
	if hist.size() >= 2:
		var prev2: Vector3 = hist[hist.size() - 2]
		if Vector2(pos.x - prev2.x, pos.z - prev2.z).length() < 15.0:
			repeated = true
	hist.append(pos)
	while hist.size() > 4:
		hist.pop_front()
	st["stall_hist"] = hist
	if repeated:
		st["stall_hist"] = []
		st["retreat_timer"] = 300
		print("[drive] pocket oscillation at ", pos, " retreat west")
		return
	st["bypass_timer"] = 300
	st["bypass_dir"] = Vector3(0.0, 0.0, 1.0) if c % 2 == 1 else Vector3(0.0, 0.0, -1.0)
	print("[drive] stalled at ", pos, " bypass #", c,
		" dir=", st["bypass_dir"], " dur=", int(st["bypass_timer"]))


func _drive_steer(st: Dictionary) -> Vector3:
	## Deterministic harness steering (autotest + benchmark traversal):
	## Ticket 008 baseline semantics (drive east; <1 m in a 45-frame
	## window with no detour active -> fixed 300-frame perpendicular
	## detour, alternating; stall checks inactive during a detour so
	## face-sliding cannot derail it), plus the oscillation retreat
	## in _start_bypass for dead-end alleys between collision boxes.
	st["check_timer"] = int(st["check_timer"]) + 1
	if int(st["check_timer"]) >= 45:
		var moved := Vector2(player.global_position.x - (st["last_check_pos"] as Vector3).x,
				player.global_position.z - (st["last_check_pos"] as Vector3).z).length()
		st["last_check_pos"] = player.global_position
		st["check_timer"] = 0
		if moved < 1.0 and int(st["bypass_timer"]) <= 0 and int(st.get("retreat_timer", 0)) <= 0:
			_start_bypass(st)
	if int(st.get("retreat_timer", 0)) > 0:
		st["retreat_timer"] = int(st["retreat_timer"]) - 1
		if int(st["retreat_timer"]) == 0:
			_start_bypass(st)
		else:
			return Vector3(-16.0, 0.0, 0.0)
	if int(st["bypass_timer"]) > 0:
		st["bypass_timer"] = int(st["bypass_timer"]) - 1
		return (st["bypass_dir"] as Vector3) * 10.0
	return Vector3(16.0, 0.0, 0.0)


func _run_benchmark() -> void:
	# Reproducible routes (Ticket 009). Renderer behaviour is identical
	# to normal play; this function only teleports the player, samples
	# process-frame intervals while `benchmark_sampling` is on, and
	# writes a machine-readable JSON summary. Routes:
	#   dense      central Harare spawn, stationary street-level view
	#   open       Norton western-corridor spawn, stationary view
	#              (less dense / open terrain representative)
	#   longview   central Harare, camera hovered 80 m up looking down
	#              across the urban area (physics frozen while sampling)
	#   traversal  central Harare, external eastward drive across chunk
	#              boundaries (same bypass steering as the autotest)
	benchmark_started_ms = Time.get_ticks_msec()
	print("[benchmark] START name=", benchmark_name, " export=",
		manifest.get("export_id", "?"), " display=", DisplayServer.get_name())
	var route_spawn := "central_harare"
	var route_desc := "dense central Harare stationary"
	if benchmark_name == "open":
		route_spawn = "norton_western_corridor"
		route_desc = "open/less-dense Norton corridor stationary"
	elif benchmark_name == "longview":
		route_desc = "elevated 80 m long-distance view over central Harare"
	elif benchmark_name == "traversal":
		route_desc = "continuous eastward traversal across chunk boundaries"
	elif benchmark_name != "dense":
		push_error("[benchmark] unknown route: " + benchmark_name)
		get_tree().quit(2)
		return
	if route_spawn != spawn_name:
		if not _teleport_to_spawn(route_spawn):
			push_error("[benchmark] route spawn unavailable in subset: " + route_spawn)
			get_tree().quit(1)
			return
	var spawn_cid := chunk_of_spawn(route_spawn)
	var ok_load: bool = await _wait_until(func() -> bool: return loaded.has(spawn_cid), 7200, "benchmark spawn chunk load")
	if not ok_load:
		get_tree().quit(1)
		return
	var ok_settle: bool = await _wait_until(func() -> bool: return loading.is_empty() and collision_add_queue.is_empty(), 7200, "benchmark streaming settle")
	print("[benchmark] settled ok=", ok_settle, " loaded=", loaded.size())
	var failures := []
	if not ok_settle:
		failures.append("streaming did not settle within timeout")
	var hover_y := 0.0
	if benchmark_name == "longview":
		hover_y = player.global_position.y + 80.0
		player.global_position.y = hover_y
		player.velocity = Vector3.ZERO
		player.set_look_yaw_pitch(0.0, -0.42)
		player.set_physics_process(false)
	else:
		player.set_look_yaw_pitch(0.0, -0.12)
	if not screenshot_path.is_empty():
		for i in range(8):
			await get_tree().process_frame
		await RenderingServer.frame_post_draw
		var img := get_viewport().get_texture().get_image()
		var serr := img.save_png(screenshot_path)
		print("[benchmark] screenshot err=", serr, " path=", screenshot_path, " size=", img.get_size())
		if screenshot_only:
			print("[benchmark] screenshot-only PASS")
			get_tree().quit(0 if serr == OK else 1)
			return
	benchmark_sampling = true
	var crossings := 0
	if benchmark_name == "traversal":
		player.external_drive = true
		var last_grid := grid_of_godot_world(player.global_position)
		var frames := 0
		var st := {"bypass_timer": 0, "retreat_timer": 0, "bypass_count": 0,
			"bypass_dir": Vector3(0.0, 0.0, 1.0),
			"last_check_pos": player.global_position, "check_timer": 0}
		while frames < 16000:
			player.external_velocity = _drive_steer(st)
			player.set_look_yaw_pitch(0.0, 0.0)
			await get_tree().physics_frame
			frames += 1
			var g := grid_of_godot_world(player.global_position)
			if g != last_grid:
				crossings += abs(g.x - last_grid.x) + abs(g.y - last_grid.y)
				last_grid = g
			if crossings >= 2 and frames > 600:
				break
		player.external_drive = false
		player.external_velocity = Vector3.ZERO
		print("[benchmark] traversal frames=", frames, " crossings=", crossings)
		# Frame-time sampling is the purpose of this route; the blind
		# central drive may loop in a CBD alley (see autotest note).
		# Record crossings honestly; fail only if it never crossed.
		if crossings < 1:
			failures.append("traversal crossed no chunk boundaries")
	else:
		for i in range(300):
			await get_tree().process_frame
	benchmark_sampling = false
	if benchmark_name == "longview":
		player.set_physics_process(true)
	var result := {
		"schema": "rd-benchmark-v1",
		"benchmark": benchmark_name,
		"route": route_desc,
		"spawn": route_spawn,
		"export_id": str(manifest.get("export_id", "?")),
		"manifest_chunks": (manifest.get("chunks", []) as Array).size(),
		"godot_version": str(Engine.get_version_info()),
		"display_server": DisplayServer.get_name(),
		"rendering_method": str(ProjectSettings.get_setting("rendering/renderer/rendering_method", "?")),
		"duration_s": float(Time.get_ticks_msec() - benchmark_started_ms) / 1000.0,
		"frame_ms": _bench_sorted_stats(benchmark_frames_ms),
		"traversal_crossings": crossings,
		"snapshot": _bench_snapshot(),
		"notes": ("frame_ms = process-frame wall intervals while sampling on this "
			+ "host. Headless = dummy renderer (CPU/logic only, NOT GPU). "
			+ "Windowed under llvmpipe/Xvfb = software GL (NOT a phone GPU). "
			+ "Render monitors are Godot Performance counters for the last "
			+ "frame and may be 0/unavailable headless."),
	}
	var written := _write_benchmark_json(result)
	print("[benchmark] result frames=", result["frame_ms"])
	print("[benchmark] wrote ", written)
	print("[benchmark] DONE failures=", failures)
	get_tree().quit(0 if failures.is_empty() else 1)


func _run_autotest() -> void:
	print("[autotest] START radius=", radius, " building_collision=", build_building_collision)
	var failures := []
	var spawn_cid := chunk_of_spawn(spawn_name)
	if spawn_cid.is_empty():
		print("[autotest] FAIL no spawn chunk for ", spawn_name)
		get_tree().quit(1)
		return
	# 1) spawn chunk loads (data + visuals) and player settles on terrain.
	await _wait_until(func() -> bool: return loaded.has(spawn_cid), 3600, "spawn chunk visual load")
	var spawned_ok: bool = await _wait_until(func() -> bool: return player.is_on_floor(), 600, "player grounded at spawn")
	if not spawned_ok:
		failures.append("player never grounded at spawn")
	var th0 = height_at_godot(player.global_position.x, player.global_position.z)
	print("[autotest] spawn grounded=", player.is_on_floor(), " player_y=",
		player.global_position.y, " sidecar_terrain_y=", th0, " loaded=", loaded.size())
	if th0 != null and absf(player.global_position.y - float(th0)) > 3.0:
		failures.append("spawn height mismatch player_y vs sidecar: %f vs %f" % [player.global_position.y, float(th0)])
	# 2) HeightMap raycast probes inside the spawn chunk (validates row
	#    order + x60 body scaling empirically).
	# Probes sit one terrain step inside the +X/+Z edges: a ray exactly on
	# a shared chunk edge is ambiguous between the two adjacent bodies.
	var probe_offsets := [Vector2(100, 100), Vector2(-900, 0), Vector2(840, 0), Vector2(0, -900), Vector2(0, 840), Vector2(-1700, -1700), Vector2(1700, 1700)]
	var centre_godot := Vector3(player.global_position.x, 0, player.global_position.z)
	# use chunk centre in Godot world for probes:
	var sc_g: Array = (chunks_by_id[spawn_cid] as Dictionary)["chunk_grid"]
	var chunk_centre := Vector3(float(sc_g[0]) * CHUNK_M + 900.0, 0.0, -(float(sc_g[1]) * CHUNK_M + 900.0))
	var max_ray_err := 0.0
	for off in probe_offsets:
		var px: float = chunk_centre.x + float(off.x)
		var pz: float = chunk_centre.z + float(off.y)
		var expect = height_at_godot(px, pz)
		if expect == null:
			continue
		var got := _raycast_down(px, pz)
		var err := absf(got - float(expect)) if not is_nan(got) else 9999.0
		max_ray_err = maxf(max_ray_err, err)
		print("[autotest] raycast probe off=", off, " got=", got, " expect=", float(expect), " err=", err)
	if max_ray_err > 2.0:
		failures.append("heightmap raycast max error %.2f m > 2.0 m (row order/scale wrong?)" % max_ray_err)
	# Ticket 009: LOD tiers + separated collision at the settled spawn.
	var settled2: bool = await _wait_until(func() -> bool: return loading.is_empty(), 7200, "spawn streaming settle (LOD)")
	if not settled2:
		failures.append("streaming did not settle at spawn within timeout")
	print("[autotest] tiers=", _lod_tier_counts(), " loaded=", loaded.keys())
	if has_lods:
		var tc := _lod_tier_counts()
		if int(tc["lod0"]) < 1:
			failures.append("no lod0 chunk resident at spawn")
		if int(tc["lod1"]) + int(tc["lod2"]) < 1:
			failures.append("no lod1/lod2 chunk resident at spawn (multi-resolution not exercised)")
		if tier_for_distance(0.0, -1) != 0 or tier_for_distance(100000.0, -1) != 2:
			failures.append("tier_for_distance raw tiers wrong")
		if tier_for_distance(tier0_max_m + 100.0, 0) != 0:
			failures.append("tier hysteresis (keep lod0 near threshold) broken")
		for cid2 in loaded.keys():
			var nd: Node = (loaded[cid2] as Dictionary).get("node", null)
			if nd != null and nd.get_child_count() > 3:
				failures.append("chunk " + str(cid2) + " has >3 visual children (multiple tiers resident?)")
	if build_building_collision and has_lods:
		var col_ok: bool = await _wait_until(func() -> bool: return (active_collision_shapes.get(spawn_cid, {}) as Dictionary).size() > 0, 3600, "spawn building collision activation")
		if not col_ok:
			failures.append("building collision never activated near player at spawn")
		else:
			# No active shape beyond the deactivation distance, in
			# any chunk (metre-radius policy, not chunk policy).
			for cid3 in active_collision_shapes.keys():
				var boxes3: Array = collision_boxes_cache.get(cid3, [])
				for idx3 in (active_collision_shapes[cid3] as Dictionary).keys():
					var c3 := _box_centre_world(cid3, boxes3[int(idx3)])
					var dd := Vector2(c3.x - player.global_position.x, c3.z - player.global_position.z).length()
					if dd > collision_deactivation_distance_m + 1.0:
						failures.append("active building shape beyond deactivation distance in " + str(cid3))
						break
			var boxes: Array = collision_boxes_cache.get(spawn_cid, [])
			if not boxes.is_empty():
				# Probe the nearest active box to the player.
				var best := -1
				var best_d2 := INF
				for i in range(boxes.size()):
					if not (active_collision_shapes.get(spawn_cid, {}) as Dictionary).has(i):
						continue
					var cc := _box_centre_world(spawn_cid, boxes[i])
					var ddx := cc.x - player.global_position.x
					var ddz := cc.z - player.global_position.z
					if ddx * ddx + ddz * ddz < best_d2:
						best_d2 = ddx * ddx + ddz * ddz
						best = i
				if best < 0:
					failures.append("no active building box in spawn chunk to probe")
				else:
					var b0: Array = boxes[best]
					var centre := _box_centre_world(spawn_cid, b0)
					var got_top := _raycast_down(centre.x, centre.z, 3)
					var expect_top := float(b0[4])
					print("[autotest] building box probe idx=", best, " got=", got_top,
						" expect_top=", expect_top, " boxes=", boxes.size(),
						" active=", _total_active_collision_shapes())
					if is_nan(got_top) or absf(got_top - expect_top) > 3.0:
						failures.append("building box raycast mismatch got=%s expect=%f" % [str(got_top), expect_top])
	if not screenshot_path.is_empty():
		# Inspection viewpoint only: 30 m above the spawn, looking down
		# across the city blocks so terrain/roads/buildings are all in frame.
		player.global_position.y += 30.0
		player.velocity = Vector3.ZERO
		player.set_look_yaw_pitch(-0.6, -0.55)
		for i in range(8):
			await get_tree().process_frame
		await RenderingServer.frame_post_draw
		var img := get_viewport().get_texture().get_image()
		var err := img.save_png(screenshot_path)
		print("[autotest] screenshot saved err=", err, " path=", screenshot_path,
			" size=", img.get_size())
		if screenshot_only:
			print("[autotest] screenshot-only PASS")
			get_tree().quit(0 if err == OK else 1)
			return
	# 3) Drive east across chunk boundaries.
	player.external_drive = true
	var start_grid := grid_of_godot_world(player.global_position)
	var crossings := 0
	var last_grid := start_grid
	var max_ground_dev := 0.0
	var fell := false
	var frames := 0
	# A straight east line crosses city blocks; steering (perpendicular
	# bypass, pocket retreat) is shared with the benchmark traversal
	# route in _drive_steer. Drive speed 16 m/s is a test-harness pace,
	# not the human walk (6 m/s) / sprint (13 m/s) controller speeds.
	var st := {"bypass_timer": 0, "retreat_timer": 0, "bypass_count": 0,
		"bypass_dir": Vector3(0.0, 0.0, 1.0),
		"last_check_pos": player.global_position, "check_timer": 0}
	while frames < 24000:
		player.external_velocity = _drive_steer(st)
		player.set_look_yaw_pitch(0.0, 0.0)
		await get_tree().physics_frame
		frames += 1
		var g := grid_of_godot_world(player.global_position)
		if g != last_grid:
			crossings += abs(g.x - last_grid.x) + abs(g.y - last_grid.y)
			last_grid = g
			print("[autotest] crossed into chunk ", g, " at frame ", frames,
				" loaded=", loaded.size(), " player_y=", player.global_position.y)
		var th = height_at_godot(player.global_position.x, player.global_position.z)
		if th != null:
			var dev := absf(player.global_position.y - float(th))
			if player.is_on_floor():
				max_ground_dev = maxf(max_ground_dev, dev)
			if player.global_position.y < float(th) - 3.0:
				fell = true
				failures.append("player fell below terrain at " + str(player.global_position))
				break
		if crossings >= 2:
			break
		if crossings >= 1 and frames >= 12000:
			# Blind cross-country steering in dense CBD blocks can
			# loop in a dead-end alley between collision boxes (a
			# human steers visually around blocks). One central
			# crossing + grounding here, plus the Goromonzi leg
			# below, proves boundary traversal/streaming without
			# making the harness route itself the assertion.
			break
	player.external_drive = false
	player.external_velocity = Vector3.ZERO
	print("[autotest] drive done frames=", frames, " crossings=", crossings,
		" max_ground_dev=", max_ground_dev, " fell=", fell)
	if crossings < 1:
		failures.append("no chunk crossing in %d frames (central leg)" % frames)
	if max_ground_dev > 3.0:
		failures.append("ground deviation %.2f m > 3.0 m during traversal" % max_ground_dev)
	# 4) Teleport to eastern corridor spawn; old chunks must unload.
	var east := "goromonzi_eastern_corridor"
	var east_cid := chunk_of_spawn(east)
	if not east_cid.is_empty() and east_cid != spawn_cid and chunks_by_id.has(east_cid):
		_teleport_to_spawn(east)
		var ok_east: bool = await _wait_until(func() -> bool: return loaded.has(east_cid), 3600, "eastern chunk load")
		if not ok_east:
			failures.append("eastern spawn chunk never loaded")
		var grounded_east: bool = await _wait_until(func() -> bool: return player.is_on_floor(), 600, "grounded at eastern spawn")
		if not grounded_east:
			failures.append("player never grounded at eastern spawn")
		print("[autotest] eastern spawn chunk=", east_cid, " loaded_now=", loaded.keys(),
			" central_still_loaded=", loaded.has(spawn_cid))
		if loaded.has(spawn_cid):
			# hysteresis may retain it briefly; wait for unload window
			var unloaded: bool = await _wait_until(func() -> bool: return not loaded.has(spawn_cid), 1800, "central chunk unload")
			if not unloaded:
				failures.append("central chunk did not unload after teleport east")
		if build_building_collision and has_lods and building_collision_bodies.has(spawn_cid):
			var col_unloaded: bool = await _wait_until(func() -> bool: return not building_collision_bodies.has(spawn_cid), 3600, "central building collision unload")
			if not col_unloaded:
				failures.append("central building collision did not unload after teleport east")
		# Eastern drive leg: at least one more boundary crossing with
		# terrain+building collision active around the player.
		var east_crossings := 0
		var east_grid := grid_of_godot_world(player.global_position)
		var frames2 := 0
		var st2 := {"bypass_timer": 0, "retreat_timer": 0, "bypass_count": 0,
			"bypass_dir": Vector3(0.0, 0.0, 1.0), "stall_hist": [],
			"last_check_pos": player.global_position, "check_timer": 0}
		player.external_drive = true
		while frames2 < 16000:
			player.external_velocity = _drive_steer(st2)
			player.set_look_yaw_pitch(0.0, 0.0)
			await get_tree().physics_frame
			frames2 += 1
			var g2 := grid_of_godot_world(player.global_position)
			if g2 != east_grid:
				east_crossings += abs(g2.x - east_grid.x) + abs(g2.y - east_grid.y)
				east_grid = g2
				print("[autotest] eastern crossed into chunk ", g2, " at frame ", frames2)
			var th2 = height_at_godot(player.global_position.x, player.global_position.z)
			if th2 != null and player.global_position.y < float(th2) - 3.0:
				failures.append("player fell below terrain (eastern leg) at " + str(player.global_position))
				break
			if east_crossings >= 1 and frames2 > 900:
				break
		player.external_drive = false
		player.external_velocity = Vector3.ZERO
		print("[autotest] eastern drive frames=", frames2, " crossings=", east_crossings)
		if east_crossings < 1:
			failures.append("no chunk crossing in eastern leg (%d frames)" % frames2)
		crossings += east_crossings
	else:
		print("[autotest] eastern spawn not in subset (single-region subset) - skipping teleport leg")
	# 5) Report.
	print("[autotest] metrics=", metrics)
	print("[autotest] loaded=", loaded.keys(), " collisions=", collision_bodies.keys())
	if failures.is_empty():
		print("[autotest] PASS crossings=", crossings, " max_ray_err=", max_ray_err,
			" max_ground_dev=", max_ground_dev)
		get_tree().quit(0)
	else:
		for f in failures:
			print("[autotest] FAIL: ", f)
		print("[autotest] RESULT FAIL")
		get_tree().quit(1)
