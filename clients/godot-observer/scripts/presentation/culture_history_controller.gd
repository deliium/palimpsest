extends RefCounted

## Bounded culture-diffusion playback over existing exact frame requests.
##
## It owns no transport and never seeks by itself. Each step asks the session
## for one exact boundary and waits for the matching acknowledgment.

signal step_requested(boundary: int, request_id: int)
signal state_changed(state: Dictionary)

var _slots: Array[int] = []
var _index := -1
var _running := false
var _pending := -1
var _request_id := 0
var _first_boundary := 0
var _revision := ""


func configure(first_boundary: int, slots: Array, revision: String) -> void:
	_first_boundary = first_boundary
	_revision = revision
	_slots = []
	for value in slots:
		if typeof(value) == TYPE_INT and int(value) >= first_boundary:
			_slots.append(int(value))
	_slots.sort()
	_index = -1
	_running = false
	_pending = -1
	_emit()


func slots() -> Array[int]:
	return _slots.duplicate()


func start() -> void:
	if _slots.is_empty():
		_emit()
		return
	_index = 0
	_running = true
	_emit()
	_request_current()


func pause() -> void:
	_running = false
	_pending = -1
	_emit()


func resume() -> void:
	if _index < 0 and not _slots.is_empty():
		_index = 0
	_running = true
	_emit()
	_request_current()


func next() -> void:
	if _index + 1 < _slots.size():
		_index += 1
		_emit()
		if _running:
			_request_current()
		return
	_running = false
	_pending = -1
	_emit()


func previous() -> void:
	if _index > 0:
		_index -= 1
		_emit()
		if _running:
			_request_current()


func cancel() -> void:
	_running = false
	_pending = -1
	_emit()


func acknowledge(request_id: int, accepted: bool) -> void:
	if request_id != _pending:
		return
	_pending = -1
	if not accepted:
		_running = false
	_emit()


func advance() -> void:
	"""Advance one slot after the caller has finished its dwell."""

	if not _running or _pending >= 0:
		return
	next()


func is_running() -> bool:
	return _running


func on_full_frame(boundary: int) -> void:
	if not _running or _index < 0:
		return
	if boundary == _slots[_index] and _pending < 0:
		_request_current()


func _request_current() -> void:
	if _index < 0 or _index >= _slots.size():
		_running = false
		_emit()
		return
	_request_id += 1
	_pending = _request_id
	step_requested.emit(_slots[_index], _request_id)


func _emit() -> void:
	state_changed.emit({
		"running": _running,
		"index": _index,
		"boundary": _slots[_index] if _index >= 0 and _index < _slots.size() else null,
		"pending": _pending,
		"revision": _revision,
	})
