extends Node

## Two independent latest-wins request slots for observer comparison.

signal pane_changed(pane: int, state: Dictionary, kind: String)
signal pane_failed(pane: int, code: String)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/comparison_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")
const ObserverUrls := preload("res://scripts/protocol/urls.gd")

const MAX_BODY := 262144
const MAX_PAGES := 4
const TIMEOUT_SECONDS := 10.0
const ROUTE := "comparison"

var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _perspective_generation := 0
var _perspective_active := false
var _supported := false
var _enabled := false
var _debug_present := false
var _inspection_present := false
var _serial := 0
var _panes: Dictionary = {}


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
	if _panes.is_empty():
		_panes = {0: _pane(), 1: _pane()}


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear("unsupported")


func set_enabled(enabled: bool) -> void:
	_enabled = enabled
	if not enabled:
		clear("closed")


func set_credentials(debug_present: bool, inspection_present: bool) -> void:
	if debug_present != _debug_present or inspection_present != _inspection_present:
		clear("credential_changed")
	_debug_present = debug_present
	_inspection_present = inspection_present


func set_perspective(active: bool, generation: int) -> void:
	if generation != _perspective_generation or active != _perspective_active:
		clear("perspective")
	_perspective_generation = generation
	_perspective_active = active


func clear(reason: String = "") -> void:
	for pane in _panes:
		var state: Dictionary = _panes[pane]
		state["generation"] = int(state.get("generation", 0)) + 1
		state["active"] = {}
		state["state"] = {}
		state["catalogue"] = {}
	busy_changed.emit(false)
	if reason != "":
		ObserverLog.debug("comparison", "cleared reason=%s" % reason)


func pane_snapshot(pane: int) -> Dictionary:
	if not _panes.has(pane):
		return {}
	return (_panes[pane].get("state", {}) as Dictionary).duplicate(true)


func catalogue_snapshot(pane: int) -> Dictionary:
	if not _panes.has(pane):
		return {}
	return (_panes[pane].get("catalogue", {}) as Dictionary).duplicate(true)


func request_catalogue(pane: int, intent: Dictionary) -> void:
	_request(pane, "catalogue", intent)


func request_series(pane: int, intent: Dictionary) -> void:
	_request(pane, "series", intent)


func deliver(route: String, status: int, body: Variant, serial: int) -> void:
	if route != ROUTE:
		return
	var pane := -1
	for candidate in _panes:
		var active: Dictionary = _panes[candidate].get("active", {})
		if int(active.get("serial", -1)) == serial:
			pane = int(candidate)
			break
	if pane < 0:
		return
	var pending: Dictionary = _panes[pane]
	var active: Dictionary = pending.get("active", {})
	pending["active"] = {}
	if int(active.get("generation", -1)) != int(pending.get("generation", 0)):
		_fail(pane, "stale")
		return
	if status != 200:
		_fail(pane, _error(status))
		return
	var kind := str(active.get("kind", ""))
	var expected: Dictionary = active.get("expected", {})
	var parsed := Models.parse_catalogue(body, expected) if kind == "catalogue" else Models.parse_page(body, expected)
	if not bool(parsed.get("ok", false)):
		_fail(pane, str(parsed.get("error", "invalid_response")))
		return
	var page: Dictionary = parsed["page"]
	if kind == "catalogue":
		pending["catalogue"] = page.duplicate(true)
	else:
		page["pages"] = int(pending.get("pages", 0)) + 1
		pending["state"] = page.duplicate(true)
	busy_changed.emit(false)
	pane_changed.emit(pane, page.duplicate(true), kind)


func _pane() -> Dictionary:
	return {"state": {}, "catalogue": {}, "active": {}, "generation": 0, "pages": 0}


func _request(pane: int, kind: String, intent: Dictionary) -> void:
	if pane not in [0, 1] or not _enabled or not _supported:
		return
	if not _panes.has(pane):
		_panes[pane] = _pane()
	var view := str(intent.get("view", "objective"))
	if view not in Models.VIEWS:
		return
	if view == "objective" and not _inspection_present:
		_fail(pane, "restricted")
		return
	if view != "objective" and not _debug_present:
		_fail(pane, "restricted")
		return
	if _perspective_active:
		_fail(pane, "perspective")
		return
	var run_id := str(intent.get("run_id", _run_id))
	if run_id.is_empty():
		_fail(pane, "identity_mismatch")
		return
	var next := intent.duplicate(true)
	next["run_id"] = run_id
	next["view"] = view
	var state: Dictionary = _panes[pane]
	state["generation"] = int(state.get("generation", 0)) + 1
	state["pages"] = 0
	_serial += 1
	var serial := _serial
	state["active"] = {
		"serial": serial, "kind": kind, "generation": int(state["generation"]),
		"expected": _expected(kind, next),
	}
	var query := _query(kind, next)
	ObserverLog.debug(
		"comparison",
		"request pane=%s kind=%s view=%s scope=%s family=%s indicator=%s" % [
			pane, kind, view, str(next.get("scope", "")),
			str(next.get("family", "")), str(next.get("indicator", "")),
		],
	)
	var path := "/v1/simulations/%s/observer/comparison" % run_id.uri_encode()
	_dispatch(path, query, serial)


func _query(kind: String, intent: Dictionary) -> Dictionary:
	var query := {"view": str(intent.get("view", ""))}
	if intent.get("revision", null) != null:
		query["revision"] = str(intent["revision"])
	if kind == "series":
		for key in ["scope", "family", "indicator", "start", "end", "stratum", "shock", "cursor"]:
			if intent.get(key, null) != null:
				query[key] = intent[key]
	return query


func _expected(kind: String, intent: Dictionary) -> Dictionary:
	if kind == "catalogue":
		return {"run_id": str(intent.get("run_id", "")), "view": str(intent.get("view", ""))}
	return {
		"run_id": str(intent.get("run_id", "")),
		"view": str(intent.get("view", "")),
		"revision": intent.get("revision", null),
		"scope": intent.get("scope", null),
		"family": intent.get("family", null),
		"indicator": intent.get("indicator", null),
		"stratum": intent.get("stratum", null),
		"shock_id": intent.get("shock", null),
		"start": intent.get("start", null),
		"end": intent.get("end", null),
	}


func _dispatch(path: String, query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	var capability := "inspection" if str(query.get("view", "")) == "objective" else "debug"
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call(capability))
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
		ObserverLog.debug("comparison", "request_failed serial=%s reason=%s" % [serial, reason])


func _fail_active(serial: int, code: String) -> void:
	for pane in _panes:
		var active: Dictionary = _panes[pane].get("active", {})
		if int(active.get("serial", -1)) == serial:
			_panes[pane]["active"] = {}
			_fail(int(pane), code)
			return


func _fail(pane: int, code: String) -> void:
	busy_changed.emit(false)
	ObserverLog.debug("comparison", "pane_failed pane=%s code=%s" % [pane, code])
	pane_failed.emit(pane, code)


func _error(status: int) -> String:
	if status == 401:
		return "unauthorized"
	if status == 403:
		return "restricted"
	if status == 404:
		return "unavailable"
	if status == 503:
		return "unavailable"
	return "invalid_response"
