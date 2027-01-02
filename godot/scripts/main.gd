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

@onready var chunk_root: Node3D = $ChunkRoot
@onready var collision_root: Node3D = $CollisionRoot
@onready var player: CharacterBody3D = $Player

var export_root_res := "res://runtime_world"
var manifest: Dictionary = {}
var chunks_by_id := {}      # cid -> manifest entry
var chunks_by_grid := {}    # Vector2i -> cid
var loaded := {}            # cid -> Node3D (chunk visual root)
var loading := {}           # cid -> {phase, paths, started_ms}
var failed := {}            # cid -> retry_at_ms
var heights_cache := {}     # cid -> {rows: Array, bounds: Rect2-ish arrays}
var collision_bodies := {}  # cid -> StaticBody3D
var metrics := {"chunk_loads_completed": 0, "chunk_loads_failed": 0,
		"peak_loaded_chunks": 0, "max_heightmap_build_ms": 0.0,
		"max_visual_instantiate_ms": 0.0, "max_building_collision_ms": 0.0}
var radius := DEFAULT_RADIUS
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
	for ch in manifest.get("chunks", []):
		var cid := str(ch["chunk_id"])
		chunks_by_id[cid] = ch
		var g: Array = ch["chunk_grid"]
		chunks_by_grid[Vector2i(int(g[0]), int(g[1]))] = cid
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
	help.position = Vector2(12, 210)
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
	var gc := grid_of_godot_world(player.global_position)
	var out := []
	for dx in range(-radius, radius + 1):
		for dy in range(-radius, radius + 1):
			var key := Vector2i(gc.x + dx, gc.y + dy)
			if chunks_by_grid.has(key):
				out.append(str(chunks_by_grid[key]))
	return out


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


func _add_mesh_collisions_recursive(node: Node) -> void:
	if node is MeshInstance3D:
		var mi := node as MeshInstance3D
		if mi.mesh != null:
			mi.create_trimesh_collision()
	for child in node.get_children():
		_add_mesh_collisions_recursive(child)


func _record_failure(cid: String, why: String) -> void:
	metrics["chunk_loads_failed"] = int(metrics["chunk_loads_failed"]) + 1
	failed[cid] = Time.get_ticks_msec() + 5000
	push_warning("[runtime] chunk " + cid + " failed: " + why + " (retry in 5s)")


func _start_visual_load(cid: String, from_data: bool) -> void:
	if loaded.has(cid) or loading.has(cid) or not from_data:
		return
	if failed.has(cid) and int(failed[cid]) > Time.get_ticks_msec():
		return
	var entry: Dictionary = chunks_by_id[cid]
	var assets: Dictionary = entry.get("assets", {})
	var paths := {}
	for kind in ["terrain", "roads", "buildings"]:
		var a: Dictionary = assets.get(kind, {})
		var rel := str(a.get("path", ""))
		if rel.is_empty():
			continue
		var full := export_root_res + "/" + rel
		if not ResourceLoader.exists(full):
			_record_failure(cid, "resource missing (not imported?): " + full)
			return
		paths[kind] = full
	loading[cid] = {"paths": paths, "started_ms": Time.get_ticks_msec(), "requested": {}}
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
			if kind == "buildings" and build_building_collision:
				var bt0 := Time.get_ticks_msec()
				_add_mesh_collisions_recursive(inst)
				var bdt := float(Time.get_ticks_msec() - bt0)
				metrics["max_building_collision_ms"] = maxf(float(metrics["max_building_collision_ms"]), bdt)
		var idt := float(Time.get_ticks_msec() - t0)
		metrics["max_visual_instantiate_ms"] = maxf(float(metrics["max_visual_instantiate_ms"]), idt)
		loading.erase(cid)
		failed.erase(cid)
		if ok_all:
			chunk_root.add_child(node)
			loaded[cid] = node
			metrics["chunk_loads_completed"] = int(metrics["chunk_loads_completed"]) + 1
			metrics["peak_loaded_chunks"] = maxi(int(metrics["peak_loaded_chunks"]), loaded.size())
			print("[runtime] loaded ", cid, " (", loaded.size(), " loaded, instantiate ",
				idt, "ms, total ", Time.get_ticks_msec() - int(rec["started_ms"]), "ms)")


func _unload_far_chunks(desired: Array) -> void:
	var keep := {}
	for cid in desired:
		keep[cid] = true
	var gc := grid_of_godot_world(player.global_position)
	for cid in loaded.keys():
		var g: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
		var dist := maxi(absi(int(g[0]) - gc.x), absi(int(g[1]) - gc.y))
		if dist > radius + UNLOAD_HYSTERESIS:
			_unload_chunk(cid)
	for cid in collision_bodies.keys():
		var g2: Array = (chunks_by_id[cid] as Dictionary)["chunk_grid"]
		var dist2 := maxi(absi(int(g2[0]) - gc.x), absi(int(g2[1]) - gc.y))
		if dist2 > radius + UNLOAD_HYSTERESIS + 1:
			var body: StaticBody3D = collision_bodies[cid]
			body.queue_free()
			collision_bodies.erase(cid)
			heights_cache.erase(cid)


func _unload_chunk(cid: String) -> void:
	if loaded.has(cid):
		(loaded[cid] as Node).queue_free()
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
	# Debug teleports (1-4) for representative spawns.
	if not autotest and _initial_spawn_done:
		pass  # handled in _unhandled_input via set_deferred-safe call below
	var desired := _desired_chunks()
	var started := 0
	for cid in desired:
		var have_data := heights_cache.has(cid)
		if not have_data:
			if _ensure_chunk_data(cid):
				have_data = true
			else:
				continue
		if have_data and not loaded.has(cid) and not loading.has(cid) and started < MAX_NEW_LOADS_PER_FRAME:
			_start_visual_load(cid, true)
			started += 1
	_poll_loading()
	_unload_far_chunks(desired)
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
	var lines := []
	lines.append("Red Dust runtime (Ticket 008)  export %s" % str(manifest.get("export_id", "?")))
	lines.append("chunk %s  pos (%.0f, %.0f, %.0f)  terrain_y %s" % [cid,
		player.global_position.x, player.global_position.y, player.global_position.z,
		("%.1f" % float(th)) if th != null else "n/a"])
	lines.append("loaded chunks %d  loading %d  radius %d" % [loaded.size(), loading.size(), radius])
	lines.append("FPS %d  static mem %.1f MB  peak chunks %d" % [
		Engine.get_frames_per_second(),
		Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0,
		int(metrics["peak_loaded_chunks"])])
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


func _raycast_down(x: float, z: float) -> float:
	var space := get_world_3d().direct_space_state
	var from := Vector3(x, float(height_at_godot(x, z) if height_at_godot(x, z) != null else 0.0) + 500.0, z)
	var to := Vector3(x, from.y - 2000.0, z)
	var query := PhysicsRayQueryParameters3D.create(from, to)
	query.collide_with_bodies = true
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
	return {"loaded_chunks": loaded.size(), "loading_chunks": loading.size(),
		"failed_chunks": failed.size(), "terrain_collision_chunks": collision_bodies.size(),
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
	var ok_settle: bool = await _wait_until(func() -> bool: return loading.is_empty(), 7200, "benchmark streaming settle")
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
		var bypass_timer := 0
		var bypass_count := 0
		var bypass_dir := Vector3(0.0, 0.0, 1.0)
		var last_check_pos := player.global_position
		var check_timer := 0
		while frames < 12000:
			check_timer += 1
			if check_timer >= 45:
				var moved := Vector2(player.global_position.x - last_check_pos.x,
						player.global_position.z - last_check_pos.z).length()
				last_check_pos = player.global_position
				check_timer = 0
				if moved < 1.0 and bypass_timer <= 0:
					bypass_timer = 300
					bypass_count += 1
					bypass_dir = Vector3(0.0, 0.0, 1.0) if bypass_count % 2 == 1 else Vector3(0.0, 0.0, -1.0)
			if bypass_timer > 0:
				bypass_timer -= 1
				player.external_velocity = bypass_dir * 10.0
			else:
				player.external_velocity = Vector3(16.0, 0.0, 0.0)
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
		if crossings < 2:
			failures.append("traversal crossed only %d chunk boundaries" % crossings)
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
	# A straight east line crosses city blocks; if the capsule stalls
	# against a building, steer perpendicular (alternating) briefly to
	# bypass it, like a player would - deterministically.
	var bypass_timer := 0
	var bypass_count := 0
	var bypass_dir := Vector3(0.0, 0.0, 1.0)
	var last_check_pos := player.global_position
	var check_timer := 0
	while frames < 16000:
		check_timer += 1
		if check_timer >= 45:
			var moved := Vector2(player.global_position.x - last_check_pos.x,
					player.global_position.z - last_check_pos.z).length()
			last_check_pos = player.global_position
			check_timer = 0
			if moved < 1.0 and bypass_timer <= 0:
				bypass_timer = 300  # ~50 m at 10 m/s: enough to clear a city block face
				bypass_count += 1
				if bypass_count % 2 == 1:
					bypass_dir = Vector3(0.0, 0.0, 1.0)
				else:
					bypass_dir = Vector3(0.0, 0.0, -1.0)
				print("[autotest] stalled at ", player.global_position, " bypass #", bypass_count, " dir=", bypass_dir)
		if bypass_timer > 0:
			bypass_timer -= 1
			player.external_velocity = bypass_dir * 10.0
		else:
			# Autotest drive speed (16 m/s) is a test harness pace, not the
			# human walk (6 m/s) / sprint (13 m/s) controller speeds.
			player.external_velocity = Vector3(16.0, 0.0, 0.0)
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
	player.external_drive = false
	player.external_velocity = Vector3.ZERO
	print("[autotest] drive done frames=", frames, " crossings=", crossings,
		" max_ground_dev=", max_ground_dev, " fell=", fell)
	if crossings < 2:
		failures.append("only %d chunk crossings in %d frames" % [crossings, frames])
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
