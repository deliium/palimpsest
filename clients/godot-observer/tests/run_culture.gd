extends SceneTree

func _init() -> void:
	call_deferred("_run")

func _run() -> void:
	var script: Script = load("res://tests/test_culture_knowledge.gd")
	var suite: RefCounted = script.new()
	var result: Variant = suite.call("run")
	if typeof(result) != TYPE_ARRAY:
		print("FAIL no failures array")
		quit(1)
		return
	var failures: Array = result
	for item in failures:
		print("FAIL %s" % item)
	print("CULTURE_FAILURES=%s" % failures.size())
	quit(0 if failures.is_empty() else 1)
