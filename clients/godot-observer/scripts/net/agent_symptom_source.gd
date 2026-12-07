extends Node

## One bounded latest-wins selected-agent symptom-cue read.
##
## This source exposes only the owner-visible `symptom_cue` ("unwell" or null).
## It never reads raw disease state and never seeks the observer.

signal state_changed(state: Dictionary)
signal failed(code: String)
signal busy_changed(busy: bool)

const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")
const ObserverUrls := preload("res://scripts/protocol/urls.gd")

const ROUTE := "symptom_cue"
const MAX_BODY := 16 * 1024
const TIMEOUT_SECONDS := 10.0
const SAFE_REASONS := [
	"stale_tick",
	"missing_identity",
	"self_body_unavailable",
	"identity_mismatch",
	"invalid_cue",
]

var _http: HTTPRequest
var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _agent_id := ""
var _tick := -1
var _epoch := 0
var _credential_generation := 0
var _supported := false
var _enabled := false
var _agent_visible_present := false
var _serial := 0
var _state: Dictionary = {}
var _active: Dictionary = {}


func configure(origin: String, token_resolver: Callable) -> void:
	_origin = origin.strip_edges().trim_suffix("/")
	_token_resolver = token_resolver


func set_transport(callable: Callable) -> void:
	_transport = callable


func set_context(run_id: String, epoch: int, credential_generation: int) -> void:
	if run_id != _run_id or epoch != _epoch or credential_generation != _credential_generation:
		clear("context_changed")
	_run_id = run_id
	_epoch = epoch
	_credential_generation = credential_generation


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear("unsupported")


func set_enabled(enabled: bool) -> void:
	_enabled = enabled
	if not enabled:
		clear("closed")


func set_credentials(agent_visible_present: bool) -> void:
	if agent_visible_present != _agent_visible_present:
		clear("credential_changed")
	_agent_visible_present = agent_visible_present


func set_target(agent_id: String, tick: int) -> void:
	if agent_id != _agent_id or tick != _tick:
		clear("target_changed")
	_agent_id = agent_id
	_tick = tick


func state_snapshot() -> Dictionary:
	return _state.duplicate(true)


func last_serial() -> int:
	return _serial


func clear(reason: String = "") -> void:
	_serial += 1
	_active = {}
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": false,
		"cue": null,
		"availability": "unavailable",
		"reason": reason,
	}
	busy_changed.emit(false)
	if reason != "":
		ObserverLog.debug("symptom_cue", "cleared reason=%s" % reason)
	state_changed.emit(state_snapshot())


func request() -> void:
	if not _enabled or not _supported:
		return
	if not _agent_visible_present:
		_fail("restricted")
		return
	if _run_id.is_empty() or _agent_id.is_empty() or _tick < 0:
		_fail("identity_mismatch")
		return
	_serial += 1
	var serial := _serial
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": true,
		"cue": null,
		"availability": "unavailable",
		"reason": "",
	}
	_active = {"serial": serial, "run_id": _run_id, "agent_id": _agent_id, "tick": _tick}
	var path := "/v1/simulations/%s/agents/%s/observation/symptom-cue" % [
		_run_id.uri_encode(), _agent_id.uri_encode(),
	]
	_dispatch(path, {"tick": _tick}, serial)


func deliver(route: String, status: int, body: Variant, serial: int) -> void:
	if route != ROUTE or int(_active.get("serial", -1)) != serial:
		return
	var expected := _active
	_active = {}
	if status != 200:
		_fail(_error(status))
		return
	if typeof(body) != TYPE_DICTIONARY:
		_fail("invalid_response")
		return
	var page: Dictionary = body
	if (
		str(page.get("surface", "")) != "agent_visible"
		or str(page.get("run_id", "")) != str(expected.get("run_id", ""))
		or str(page.get("agent_id", "")) != str(expected.get("agent_id", ""))
		or int(page.get("tick", -1)) != int(expected.get("tick", -1))
	):
		_fail("identity_mismatch")
		return
	var availability := str(page.get("availability", "unavailable"))
	var cue: Variant = page.get("symptom_cue", null)
	if cue != null and str(cue) != "unwell":
		_fail("invalid_cue")
		return
	var reason: Variant = page.get("reason_code", null)
	if reason != null and str(reason) not in SAFE_REASONS:
		reason = null
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": false,
		"cue": null if cue == null else "unwell",
		"availability": availability,
		"reason": reason,
	}
	busy_changed.emit(false)
	state_changed.emit(state_snapshot())


func _dispatch(path: String, query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call("agent_visible"))
	if token.is_empty():
		_fail_active(serial, "restricted")
		return
	if not _transport.is_null():
		_transport.call(ROUTE, path, query, serial)
		return
	if _origin.is_empty():
		_fail_active(serial, "request_failed")
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_fail_active(serial, str(built.get("reason_code", "request_failed")))
		return
	call_deferred("_issue", str(built["url"]), token, serial)


func _issue(url: String, token: String, serial: int) -> void:
	var http := HttpClient.new()
	add_child(http)
	http.get_completed.connect(_on_completed.bind(serial, http))
	http.get_json(url, ROUTE, token, "object", TIMEOUT_SECONDS, MAX_BODY)


func _on_completed(
	route: String, status: int, body: Variant, reason: String, serial: int, http: Node
) -> void:
	if is_instance_valid(http):
		http.queue_free()
	if route != ROUTE:
		return
	deliver(route, status, body, serial)
	if status != 200:
		ObserverLog.debug("symptom_cue", "request_failed serial=%s reason=%s" % [serial, reason])


func _fail_active(serial: int, code: String) -> void:
	if int(_active.get("serial", -1)) == serial:
		_active = {}
		_fail(code)


func _fail(code: String) -> void:
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": false,
		"cue": null,
		"availability": "unavailable",
		"reason": code,
	}
	busy_changed.emit(false)
	ObserverLog.debug("symptom_cue", "failed code=%s" % code)
	failed.emit(code)
	state_changed.emit(state_snapshot())


func _error(status: int) -> String:
	if status == 401 or status == 403:
		return "restricted"
	if status == 404:
		return "unavailable"
	return "request_failed"
