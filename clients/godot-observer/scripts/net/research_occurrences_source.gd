extends Node

## Bounded ordinary-experiment occurrence lane for SCIENCE mode.
##
## This lane is inspection-only and never returns owner metadata or hidden
## receipts. It uses its own HTTP request so perspective clearing does not touch
## ordinary observer reads.

signal occurrences_changed(rows: Array)
signal busy_changed(busy: bool)

const Protocol := preload("res://scripts/protocol/models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 256 * 1024
const TIMEOUT_SECONDS := 10.0

var _http: HTTPRequest
var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _boundary := -1
var _window_start := -1
var _generation := 0
var _serial := 0
var _meta: Dictionary = {}
var _supported := false
var _enabled := false
var _inspection_present := false


func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = TIMEOUT_SECONDS
	_http.body_size_limit = MAX_BODY
	_http.max_redirects = 0
	add_child(_http)
	_http.request_completed.connect(_on_completed)


func configure(origin: String, token_resolver: Callable) -> void:
	_origin = origin.strip_edges().trim_suffix("/")
	_token_resolver = token_resolver


func set_transport(callable: Callable) -> void:
	_transport = callable


func deliver(response_code: int, body_text: String, serial: int = -1) -> void:
	if serial >= 0 and serial != int(_meta.get("serial", -1)):
		return
	_on_text(response_code, body_text)


func set_context(run_id: String, epoch: int, credential_generation: int) -> void:
	if run_id != _run_id or epoch != _epoch or credential_generation != _credential_generation:
		clear()
	_run_id = run_id
	_epoch = epoch
	_credential_generation = credential_generation


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear()


func set_enabled(enabled: bool) -> void:
	_enabled = enabled
	if not enabled:
		clear()


func set_credentials(inspection_present: bool) -> void:
	if inspection_present != _inspection_present:
		clear()
	_inspection_present = inspection_present


func set_scope(boundary: int, window_start: int) -> void:
	if boundary != _boundary or window_start != _window_start:
		_boundary = boundary
		_window_start = window_start
		clear()


func request() -> void:
	if not _enabled or not _supported or _boundary <= 0 or not _inspection_present:
		return
	_generation += 1
	_serial += 1
	_meta = {"generation": _generation, "serial": _serial}
	var query := {
		"event_type": "experiment_resolved",
		"from_tick": maxi(0, _window_start),
		"to_tick": _boundary - 1,
		"limit": 25,
	}
	var path := "/v1/simulations/%s/observer/events" % str(_run_id).uri_encode()
	if not _transport.is_null():
		busy_changed.emit(true)
		_transport.call("research_occurrences", path, query, _serial)
		return
	if _origin.is_empty():
		_emit([])
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_emit([])
		return
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call("inspection"))
	var headers := HttpClient.build_headers(token)
	busy_changed.emit(true)
	call_deferred("_issue", str(built["url"]), headers)


func clear() -> void:
	_generation += 1
	if _http != null:
		_http.cancel_request()
	_meta = {}
	busy_changed.emit(false)
	occurrences_changed.emit([])


func _issue(url: String, headers: PackedStringArray) -> void:
	if _http.request(url, headers, HTTPClient.METHOD_GET) != OK:
		_emit([])


func _on_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result != HTTPRequest.RESULT_SUCCESS or body.size() > MAX_BODY or response_code != 200:
		_emit([])
		return
	_on_text(response_code, body.get_string_from_utf8())


func _on_text(response_code: int, text: String) -> void:
	if response_code != 200 or not text.begins_with("{") or not text.ends_with("}"):
		_emit([])
		return
	var parsed: Variant = JSON.parse_string(text)
	var page := Protocol.parse_event_page(parsed)
	if not page.ok:
		_emit([])
		return
	var rows: Array = []
	for event in page.value.events:
		if str(event.domain_kind) != "experiment_resolved" and str(event.type) != "experiment_resolved":
			continue
		if int(event.tick) < 0 or int(event.tick) >= _boundary:
			continue
		rows.append({
			"row_kind": "science_experiment",
			"row_id": str(event.event_id),
			"location_id": event.origin_location_id,
			"receipt_tick": int(event.tick),
		})
	_emit(rows)


func _emit(rows: Array) -> void:
	busy_changed.emit(false)
	occurrences_changed.emit(rows)
	ObserverLog.debug("research_occurrences", "rows=%s" % rows.size())
