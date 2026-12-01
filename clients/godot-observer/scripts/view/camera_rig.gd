extends Camera2D

const ObserverLog := preload("res://scripts/log.gd")

const MIN_ZOOM := 0.35
const MAX_ZOOM := 2.5
const FIT_MIN_ZOOM := 0.05
const TRANSITION_MSEC := 220

signal transition_settled
signal transition_interrupted
signal coarse_glyph_selected(kind: String, row_id: String)

const DRAG_THRESHOLD := 8.0

var _dragging := false
var _tween: Tween = null
var _transition_started_msec := 0
var _press_position: Variant = null
var _coarse_input := false
var _hit_resolver: Callable


func _ready() -> void:
	enabled = true


func set_coarse_input(enabled: bool, hit_resolver: Callable = Callable()) -> void:
	_coarse_input = enabled
	_hit_resolver = hit_resolver
	reset_gesture()


func reset_gesture() -> void:
	_press_position = null
	_dragging = false


func cancel_transition() -> void:
	_cancel_transition()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_WHEEL_UP and button.pressed:
			_zoom_by(1.1)
			get_viewport().set_input_as_handled()
		elif button.button_index == MOUSE_BUTTON_WHEEL_DOWN and button.pressed:
			_zoom_by(0.9)
			get_viewport().set_input_as_handled()
		elif button.button_index == MOUSE_BUTTON_LEFT:
			_cancel_transition()
			if button.pressed:
				_press_position = button.position
				_dragging = not _coarse_input
			elif _press_position != null:
				var start: Variant = _press_position
				_press_position = null
				var was_dragging := _dragging
				_dragging = false
				if not was_dragging and _coarse_input and start.distance_to(button.position) <= DRAG_THRESHOLD:
					_dispatch_coarse_click()
	elif event is InputEventMouseMotion and _press_position != null:
		var motion := event as InputEventMouseMotion
		var start: Vector2 = _press_position
		if not _dragging and start.distance_to(motion.position) > DRAG_THRESHOLD:
			_dragging = true
			_cancel_transition()
		if _dragging:
			position -= motion.relative / zoom
			_log("pan")


func _dispatch_coarse_click() -> void:
	if _hit_resolver.is_null():
		return
	var glyph: Variant = _hit_resolver.call(get_global_mouse_position())
	if typeof(glyph) != TYPE_DICTIONARY or glyph.is_empty():
		return
	var kind := str(glyph.get("kind", ""))
	var row_id := str(glyph.get("id", ""))
	if kind == "" or row_id == "":
		return
	coarse_glyph_selected.emit(kind, row_id)
	get_viewport().set_input_as_handled()


func zoom_step(factor: float) -> void:
	_zoom_by(factor)


func reset_to(target: Vector2) -> void:
	_cancel_transition()
	zoom = Vector2.ONE
	position = target
	_log("reset")


func focus_on(target: Vector2) -> void:
	if not target.is_finite():
		return
	_cancel_transition()
	position = target
	_log("focus")


func transition_to(center: Vector2, target_zoom: float, animate: bool = true) -> bool:
	if not center.is_finite() or not is_finite(target_zoom) or target_zoom <= 0.0:
		_log("transition_rejected")
		return false
	var next_zoom := clampf(target_zoom, FIT_MIN_ZOOM, MAX_ZOOM)
	_cancel_transition()
	if not animate or not is_inside_tree():
		position = center
		zoom = Vector2(next_zoom, next_zoom)
		_log("transition_instant")
		return true
	_transition_started_msec = Time.get_ticks_msec()
	_tween = create_tween()
	_tween.set_trans(Tween.TRANS_SINE)
	_tween.set_ease(Tween.EASE_IN_OUT)
	_tween.set_parallel(true)
	_tween.tween_property(self, "position", center, TRANSITION_MSEC / 1000.0)
	_tween.tween_property(self, "zoom", Vector2(next_zoom, next_zoom), TRANSITION_MSEC / 1000.0)
	_tween.finished.connect(func() -> void:
		_tween = null
		_log("transition_done", Time.get_ticks_msec() - _transition_started_msec)
		transition_settled.emit()
	)
	_log("transition_start")
	return true


func is_transitioning() -> bool:
	return _tween != null and _tween.is_valid()


func _zoom_by(factor: float) -> void:
	_cancel_transition()
	var floor_zoom := FIT_MIN_ZOOM if zoom.x < MIN_ZOOM else MIN_ZOOM
	var next := clampf(zoom.x * factor, floor_zoom, MAX_ZOOM)
	zoom = Vector2(next, next)
	_log("zoom")


func _cancel_transition() -> void:
	var interrupted := _tween != null and _tween.is_valid()
	if interrupted:
		_tween.kill()
	_tween = null
	if interrupted:
		_log("transition_interrupted", Time.get_ticks_msec() - _transition_started_msec)
		transition_interrupted.emit()


func _log(reason: String, elapsed_ms: int = -1) -> void:
	var suffix := "" if elapsed_ms < 0 else " elapsed_ms=%s" % elapsed_ms
	ObserverLog.debug(
		"camera", "view_changed zoom=%s reason=%s%s" % [zoom.x, reason, suffix]
	)
