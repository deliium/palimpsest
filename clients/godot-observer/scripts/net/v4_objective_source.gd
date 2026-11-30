extends Node

## Dedicated read path for ordinary objective V4 representations. It owns its
## own HTTPRequest and never shares the playback queue.

signal page_ready(page: Dictionary)
signal load_failed(reason_code: String)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/v4_objective_models.gd")
const ObserverLog := preload("res://scripts/log.gd")

var _http: HTTPRequest
var _origin := ""
var _token := ""
var _run_id := ""
var _family := "infrastructure"
var _tick := -1
var _through: Variant = null
var _generation := 0
var _in_flight := false
var _pending: Dictionary = {}
var _revision := ""
var _after_key: Variant = null


func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = 5.0
	_http.body_size_limit = Models.MAX_BODY
	_http.max_redirects = 0
	add_child(_http)
	_http.request_completed.connect(_on_completed)


func configure(origin: String, token: String) -> void:
	_origin = origin.strip_edges().trim_suffix("/")
	_token = token.strip_edges()


func set_family(family: String) -> bool:
	if not Models.supported_family(family):
		return false
	_family = family
	_revision = ""
	_after_key = null
	return true


func invalidate() -> void:
	_generation += 1
	_pending.clear()
	_run_id = ""
	_tick = -1
	_through = null
	_revision = ""
	_after_key = null


func request_scope(run_id: String, tick: int, through_sequence: Variant) -> void:
	if run_id.is_empty() or tick < 0:
		return
	_generation += 1
	_run_id = run_id
	_tick = tick
	_through = through_sequence
	_revision = ""
	_after_key = null
	_queue({"generation": _generation})


func load_more() -> void:
	if _revision.is_empty() or _after_key == null:
		return
	_queue({
		"generation": _generation,
		"revision": _revision,
		"after_key": _after_key,
	})


func _queue(intent: Dictionary) -> void:
	if _in_flight:
		_pending = intent
		return
	_start(intent)


func _start(intent: Dictionary) -> void:
	if _origin.is_empty():
		load_failed.emit("origin_missing")
		return
	var url := "%s/v1/simulations/%s/observer/representations/OBJECTIVE/%s" % [
		_origin, _run_id.uri_encode(), _family,
	]
	var query: Array[String] = ["tick=%d" % _tick]
	if _through != null:
		query.append("through_sequence=%d" % int(_through))
	if intent.has("revision"):
		query.append("revision=%s" % str(intent["revision"]))
	if intent.has("after_key"):
		query.append("after_key=%s" % str(intent["after_key"]).uri_encode())
	url += "?" + "&".join(query)
	var headers := PackedStringArray(["Accept: application/json"])
	if not _token.is_empty():
		headers.append("x-palimpsest-token: %s" % _token)
	_in_flight = true
	busy_changed.emit(true)
	var err := _http.request(url, headers, HTTPClient.METHOD_GET)
	if err != OK:
		_in_flight = false
		busy_changed.emit(false)
		load_failed.emit("request_failed")


func _on_completed(
	result: int,
	response_code: int,
	_headers: PackedStringArray,
	body: PackedByteArray,
) -> void:
	_in_flight = false
	busy_changed.emit(false)
	if body.size() > Models.MAX_BODY:
		load_failed.emit("body_too_large")
		_finish_pending()
		return
	if result != HTTPRequest.RESULT_SUCCESS:
		load_failed.emit("transport_failed")
		_finish_pending()
		return
	if response_code < 200 or response_code >= 300:
		load_failed.emit("http_%d" % response_code)
		_finish_pending()
		return
	var parsed: Variant = JSON.parse_string(body.get_string_from_utf8())
	var decoded := Models.parse_page(parsed, _family)
	if not bool(decoded.get("ok", false)):
		ObserverLog.warn("v4", "malformed_reply reason_code=%s" % str(decoded.get("reason_code", "")))
		load_failed.emit(str(decoded.get("reason_code", "invalid_json")))
		_finish_pending()
		return
	var page: Dictionary = decoded["page"]
	_revision = str(page.get("revision", ""))
	_after_key = page.get("next_after_key", null)
	page_ready.emit(page)
	_finish_pending()


func _finish_pending() -> void:
	if _pending.is_empty():
		return
	var intent := _pending
	_pending = {}
	if int(intent.get("generation", -1)) != _generation:
		return
	_start(intent)
