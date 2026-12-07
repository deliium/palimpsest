extends Node

## One bounded latest-wins collapse/recovery history read.
##
## The source renders the retained analytical report view. It never seeks the
## observer, manufactures map coordinates or infers collapse from fragmentation.

signal state_changed(state: Dictionary)
signal failed(code: String)
signal busy_changed(busy: bool)

const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")
const ObserverUrls := preload("res://scripts/protocol/urls.gd")

const ROUTE := "collapse_history"
const MAX_BODY := 256 * 1024
const TIMEOUT_SECONDS := 10.0
const FAMILY := "collapse-recovery"
const MAX_ROWS := 25
const SAFE_REASONS := [
	"research_reports_corrupt",
	"research_report_not_found",
	"invalid_research_report_query",
	"restricted",
]

var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _revision := ""
var _epoch := 0
var _credential_generation := 0
var _perspective_generation := 0
var _perspective_active := false
var _supported := false
var _enabled := false
var _debug_present := false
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


func set_credentials(debug_present: bool) -> void:
	if debug_present != _debug_present:
		clear("credential_changed")
	_debug_present = debug_present


func set_perspective(active: bool, generation: int) -> void:
	if generation != _perspective_generation or active != _perspective_active:
		clear("perspective")
	_perspective_generation = generation
	_perspective_active = active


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
		"sections": [],
		"revision": "",
		"boundary": -1,
		"coverage_reason": null,
		"reason": reason,
	}
	busy_changed.emit(false)
	if reason != "":
		ObserverLog.debug("collapse_history", "cleared reason=%s" % reason)
	state_changed.emit(state_snapshot())


func request(revision: String = "") -> void:
	if not _enabled or not _supported:
		return
	if not _debug_present:
		_fail("restricted")
		return
	if _perspective_active:
		_fail("perspective")
		return
	if _run_id.is_empty():
		_fail("identity_mismatch")
		return
	if revision != "":
		_revision = revision
	_serial += 1
	var serial := _serial
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": true,
		"sections": [],
		"revision": _revision,
		"boundary": -1,
		"coverage_reason": null,
		"reason": "",
	}
	_active = {"serial": serial, "run_id": _run_id, "revision": _revision}
	var query := {"limit": MAX_ROWS}
	if _revision != "":
		query["revision"] = _revision
	var path := "/v1/simulations/%s/research/reports/%s" % [
		_run_id.uri_encode(), FAMILY,
	]
	_dispatch(path, query, serial)


func deliver(route: String, status: int, body: Variant, serial: int) -> void:
	if route != ROUTE or int(_active.get("serial", -1)) != serial:
		return
	var expected := _active
	_active = {}
	if status != 200:
		_fail(_error(status))
		return
	if typeof(body) != TYPE_DICTIONARY:
		_fail("research_reports_corrupt")
		return
	var page: Dictionary = body
	if (
		str(page.get("family", "")) != FAMILY
		or str(page.get("run_id", "")) != str(expected.get("run_id", ""))
	):
		_fail("identity_mismatch")
		return
	var revision := str(page.get("revision", ""))
	if revision.length() != 64:
		_fail("research_reports_corrupt")
		return
	var sections: Variant = page.get("sections", [])
	if typeof(sections) != TYPE_ARRAY:
		_fail("research_reports_corrupt")
		return
	var coverage: Variant = page.get("coverage_reason", null)
	if coverage != null and str(coverage) not in SAFE_REASONS:
		coverage = null
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": false,
		"sections": (sections as Array).duplicate(true),
		"revision": revision,
		"boundary": int(page.get("boundary", -1)),
		"coverage_reason": coverage,
		"reason": "",
	}
	busy_changed.emit(false)
	state_changed.emit(state_snapshot())


func _dispatch(path: String, query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call("debug"))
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
		ObserverLog.debug("collapse_history", "request_failed serial=%s reason=%s" % [serial, reason])


func _fail_active(serial: int, code: String) -> void:
	if int(_active.get("serial", -1)) == serial:
		_active = {}
		_fail(code)


func _fail(code: String) -> void:
	_state = {
		"generation": int(_state.get("generation", 0)) + 1,
		"active": false,
		"sections": [],
		"revision": _revision,
		"boundary": -1,
		"coverage_reason": null,
		"reason": code,
	}
	busy_changed.emit(false)
	ObserverLog.debug("collapse_history", "failed code=%s" % code)
	failed.emit(code)
	state_changed.emit(state_snapshot())


func _error(status: int) -> String:
	if status == 401 or status == 403:
		return "restricted"
	if status == 404:
		return "research_report_not_found"
	return "research_reports_corrupt"
