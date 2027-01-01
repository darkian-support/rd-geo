extends CharacterBody3D
## Minimal on-foot player for the Ticket 008 runtime harness.
## Desktop: WASD/arrows + mouse look (click to capture), Shift sprint, Space jump.
## Touch: left-half drag = virtual joystick move, right-half drag = look.
## No gameplay systems (vehicles, NPCs, combat, inventory) by design.

const WALK_SPEED := 6.0
const SPRINT_SPEED := 13.0
const GRAVITY := 22.0
const JUMP_VELOCITY := 6.0
const MOUSE_SENS := 0.0025
const TOUCH_SENS := 0.004

var yaw := 0.0  # 0 = looking north (-Z)
var pitch := 0.0
var external_drive := false
var external_velocity := Vector3.ZERO
var grounded_frames := 0

var _head: Node3D
var _touches := {}  # index -> {origin: Vector2, current: Vector2, side: int}
var _joy_vector := Vector2.ZERO


func _ready() -> void:
	_head = get_node_or_null("Head") as Node3D
	_ensure_input_actions()
	floor_snap_length = 0.6
	floor_max_angle = deg_to_rad(65.0)
	safe_margin = 0.04


func _ensure_input_actions() -> void:
	var defs := {
		"move_forward": [KEY_W, KEY_UP],
		"move_back": [KEY_S, KEY_DOWN],
		"move_left": [KEY_A, KEY_LEFT],
		"move_right": [KEY_D, KEY_RIGHT],
		"sprint": [KEY_SHIFT],
		"jump": [KEY_SPACE],
	}
	for action in defs.keys():
		if not InputMap.has_action(action):
			InputMap.add_action(action)
			for keycode in defs[action]:
				var ev := InputEventKey.new()
				ev.physical_keycode = keycode
				InputMap.action_add_event(action, ev)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		var mm := event as InputEventMouseMotion
		rotate_look(-mm.relative.x * MOUSE_SENS, -mm.relative.y * MOUSE_SENS)
	elif event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.pressed and mb.button_index == MOUSE_BUTTON_LEFT:
			Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	elif event is InputEventKey:
		var kb := event as InputEventKey
		if kb.pressed and kb.keycode == KEY_ESCAPE:
			Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	elif event is InputEventScreenTouch:
		var st := event as InputEventScreenTouch
		var half := get_viewport().get_visible_rect().size.x * 0.5
		var side := 0 if st.position.x < half else 1
		if st.pressed:
			_touches[st.index] = {"origin": st.position, "current": st.position, "side": side}
		else:
			_touches.erase(st.index)
			_update_joy()
	elif event is InputEventScreenDrag:
		var sd := event as InputEventScreenDrag
		if _touches.has(sd.index):
			var rec: Dictionary = _touches[sd.index]
			if int(rec["side"]) == 1:
				rotate_look(-sd.relative.x * TOUCH_SENS, -sd.relative.y * TOUCH_SENS)
			rec["current"] = sd.position
			_touches[sd.index] = rec
			_update_joy()


func _update_joy() -> void:
	_joy_vector = Vector2.ZERO
	for rec in _touches.values():
		if int(rec["side"]) == 0:
			var d: Vector2 = (rec["current"] - rec["origin"]) / 70.0
			_joy_vector = Vector2(clampf(d.x, -1.0, 1.0), clampf(d.y, -1.0, 1.0))


func rotate_look(dyaw: float, dpitch: float) -> void:
	yaw += dyaw
	pitch = clampf(pitch + dpitch, -1.4, 1.4)
	rotation = Vector3(0.0, yaw, 0.0)
	if _head:
		_head.rotation = Vector3(pitch, 0.0, 0.0)


func set_look_yaw_pitch(new_yaw: float, new_pitch: float = 0.0) -> void:
	yaw = new_yaw
	pitch = clampf(new_pitch, -1.4, 1.4)
	rotation = Vector3(0.0, yaw, 0.0)
	if _head:
		_head.rotation = Vector3(pitch, 0.0, 0.0)


func _physics_process(_delta: float) -> void:
	var wish := Vector2.ZERO
	if external_drive:
		wish = Vector2(external_velocity.x, external_velocity.z)
	else:
		var f := Input.get_action_strength("move_forward") - Input.get_action_strength("move_back")
		var r := Input.get_action_strength("move_right") - Input.get_action_strength("move_left")
		wish = Vector2(r, -f)
		if _joy_vector != Vector2.ZERO:
			wish = Vector2(_joy_vector.x, _joy_vector.y)
	var speed := SPRINT_SPEED if (Input.is_action_pressed("sprint") or external_drive) else WALK_SPEED
	if external_drive:
		speed = Vector2(external_velocity.x, external_velocity.z).length()
	var basis_yaw := Basis(Vector3.UP, yaw)
	var dir3 := (basis_yaw * Vector3(wish.x, 0.0, wish.y if not external_drive else wish.y))
	# For touch joystick, wish.y forward is -joy.y handled above via Vector3(x,0,-f);
	# joystick drag up (negative y) should move forward:
	if not external_drive and _joy_vector != Vector2.ZERO:
		dir3 = basis_yaw * Vector3(_joy_vector.x, 0.0, _joy_vector.y)
	if dir3.length() > 0.001:
		dir3 = dir3.normalized() * minf(1.0, wish.length()) * speed if not external_drive else dir3
	velocity.x = dir3.x
	velocity.z = dir3.z
	else:
		velocity.x = 0.0
		velocity.z = 0.0
	if not is_on_floor():
		velocity.y -= GRAVITY * _delta
	else:
		grounded_frames += 1
		if velocity.y < 0.0:
			velocity.y = -0.5
		if not external_drive and Input.is_action_pressed("jump"):
			velocity.y = JUMP_VELOCITY
	move_and_slide()
