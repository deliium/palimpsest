extends Node

## Dedicated latest-wins transport for observer-culture-page-v1.

signal state_changed(state: Dictionary)
signal busy_changed(busy: bool)
signal request_finished(request: Dictionary)

const Models := preload("res://scripts/protocol/culture_knowledge_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 262144
const MAX_PAGES := 4
const TIMEOUT_SECONDS := 10.0
const ROUTE := "culture_knowledge"

var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _perspective_generation := 0
var _perspective_active := false
var _generation := 0
var _serial := 0
var _active: Dictionary = {}
var _state: Dictionary = {}
var _scope: Dictionary = {}
var _supported := false
var _enabled := false
var _debug_present := false
var _inspection_present := false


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


func set_scope(scope: Dictionary) -> void:
	if scope != _scope:
		clear("scope_changed")
		_scope = scope.duplicate(true)


func request_page(intent: Dictionary) -> void:
	if not _enabled or not _supported:
		return
	var family := str(intent.get("family", ""))
	var view := str(intent.get("view", ""))
	var section := str(intent.get("section", ""))
	if family not in Models.FAMILIES or view not in Models.VIEWS or section not in Models.SECTIONS:
		return
	if view == "agent" and str(intent.get("owner_id", "")).is_empty():
		return
	if view == "objective" and not _inspection_present:
		_fail(intent, "restricted")
		return
	if view != "objective" and not _debug_present:
		_fail(intent, "restricted")
		return
	if view != "objective" and _perspective_active and str(intent.get("owner_id", "")) != str(intent.get("perspective_owner_id", "")):
		return
	var next := intent.duplicate(true)
	next["generation"] = _generation
	_start(next)


func clear(reason: String = "") -> void:
	_generation += 1
	_serial += 1
	_active.clear()
	_state.clear()
	busy_changed.emit(false)
	state_changed.emit({})
	if reason != "":
		ObserverLog.debug("culture_knowledge", "cleared reason=%s" % reason)


func state_snapshot() -> Dictionary:
	return _state.duplicate(true)


func _start(intent: Dictionary) -> void:
	_serial += 1
	var serial := _serial
	_active = {
		"serial": serial,
		"generation": int(intent.get("generation", _generation)),
		"intent": intent.duplicate(true),
	}
	var query := {
		"section": str(intent.get("section", "")),
		"family": str(intent.get("family", "")),
		"view": str(intent.get("view", "")),
		"limit": int(intent.get("limit", 25)),
	}
	if intent.get("owner_id", null) != null:
		query["owner_id"] = str(intent["owner_id"])
	if intent.get("boundary", null) != null:
		query["boundary"] = int(intent["boundary"])
	if intent.get("trait_id", null) != null:
		query["trait_id"] = str(intent["trait_id"])
	if intent.get("revision", null) != null:
		query["revision"] = str(intent["revision"])
	if intent.get("cursor", null) != null:
		query["cursor"] = str(intent["cursor"])
	ObserverLog.debug(
		"culture_knowledge",
		"request section=%s family=%s view=%s owner=%s boundary=%s revision=%s trait=%s" % [
			str(query.get("section", "")), str(query.get("family", "")),
			str(query.get("view", "")), str(query.get("owner_id", "")),
			str(query.get("boundary", "")), str(query.get("revision", "")) != "",
			str(query.get("trait_id", "")) != "",
		],
	)
	var path := "/v1/simulations/%s/observer/culture-knowledge" % str(_run_id).uri_encode()
	_dispatch(path, query, serial)


func _dispatch(path: String, query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	var capability := "inspection" if str(query.get("view", "")) == "objective" else "debug"
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call(capability))
	if token.is_empty():
		_finish_failed(serial, "restricted")
		return
	if not _transport.is_null():
		_transport.call(ROUTE, path, query, serial)
		return
	if _origin.is_empty():
		_finish_failed(serial, "request_failed")
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_finish_failed(serial, str(built.get("reason_code", "request_failed")))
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
	if not _active.has("serial") or int(_active.get("serial", -1)) != serial:
		return
	var request: Dictionary = _active.duplicate(true)
	_active.clear()
	if status != 200:
		_finish_failed(serial, _error(_error_code(status, reason)))
		return
	var parsed := Models.parse_page(body, _expected(request["intent"]))
	if not bool(parsed.get("ok", false)):
		ObserverLog.debug(
			"culture_knowledge",
			"parse_failed reason=%s" % str(parsed.get("error", "invalid_response")),
		)
		_finish_failed(serial, str(parsed.get("error", "invalid_response")))
		return
	if int(request.get("generation", -1)) != _generation:
		_finish_failed(serial, "stale")
		return
	_state = parsed["page"]
	_state["pages"] = int(_state.get("pages", 0)) + 1
	_state["intent"] = request["intent"].duplicate(true)
	busy_changed.emit(false)
	state_changed.emit(_state.duplicate(true))
	request_finished.emit({"serial": serial, "outcome": "accepted", "page": _state.duplicate(true)})


func _expected(intent: Dictionary) -> Dictionary:
	return {
		"run_id": _run_id,
		"revision": intent.get("revision", null),
		"family": str(intent.get("family", "")),
		"view": str(intent.get("view", "")),
		"owner_id": intent.get("owner_id", null),
		"section": str(intent.get("section", "")),
		"boundary": int(intent.get("boundary", 0)) if intent.get("boundary", null) != null else null,
		"trait_id": intent.get("trait_id", null),
	}


func _error_code(status: int, reason: String) -> String:
	if status == 409 and reason in ["observer_culture_revision_changed", "observer_culture_boundary_mismatch"]:
		return reason
	if status == 401:
		return "unauthorized"
	if status == 403:
		return "restricted"
	if status == 404:
		return "unavailable"
	if status == 503:
		return "unavailable"
	if reason == "response_too_large":
		return "truncated"
	return "invalid_response"


func _error(code: String) -> String:
	match code:
		"unauthorized", "restricted":
			return "Access required"
		"unavailable":
			return "Unavailable"
		"observer_culture_revision_changed":
			return "Revision changed — reopen"
		"observer_culture_boundary_mismatch":
			return "Revision changed — reopen"
		"truncated":
			return "Partial evidence"
		_:
			return "Invalid response"


func _fail(intent: Dictionary, code: String) -> void:
	busy_changed.emit(false)
	request_finished.emit({
		"serial": 0,
		"outcome": "rejected",
		"code": code,
		"intent": intent.duplicate(true),
	})


func _finish_failed(serial: int, message: String) -> void:
	busy_changed.emit(false)
	ObserverLog.debug("culture_knowledge", "request_failed serial=%s" % serial)
	request_finished.emit({
		"serial": serial,
		"outcome": "rejected",
		"message": message,
		"state": _state.duplicate(true),
	})
