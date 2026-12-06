extends Node2D

## Reusable MultiMesh icon batch with a bounded fallback. Hover/hit testing uses
## the inverse instance transform; no CanvasItem is allocated per dense icon.

const RenderLod := preload("res://scripts/presentation/render_lod.gd")

const ICON_PX := 12.0

var _multimesh: MultiMesh
var _instance_ids: Array[String] = []
var _points: Array[Vector2] = []
var _overflow := 0
var _texture: Texture2D = null

@onready var _surface: MultiMeshInstance2D = get_node_or_null("Surface")


func _ready() -> void:
	if _surface == null:
		_surface = MultiMeshInstance2D.new()
		_surface.name = "Surface"
		add_child(_surface)
	_ensure_multimesh()


func set_texture(texture: Texture2D) -> void:
	_texture = texture
	if _surface != null:
		_surface.texture = texture
		_surface.visible = texture != null


func _ensure_multimesh() -> void:
	if _multimesh != null:
		return
	_multimesh = MultiMesh.new()
	_multimesh.transform_format = MultiMesh.TRANSFORM_2D
	_multimesh.use_colors = true
	_multimesh.mesh = QuadMesh.new()
	var quad := _multimesh.mesh as QuadMesh
	quad.size = Vector2(ICON_PX, ICON_PX)
	if _surface != null:
		_surface.multimesh = _multimesh
		_surface.visible = _texture != null


func apply(icons: Array, pinned_ids: Array = [], viewport_center: Vector2 = Vector2.ZERO) -> void:
	_ensure_multimesh()
	var plan: Dictionary = RenderLod.icon_plan(
		icons, pinned_ids, viewport_center
	)
	var selected: Array = plan.get("icons", [])
	_overflow = int(plan.get("overflow", 0))
	_instance_ids = []
	_points = []
	var count := selected.size()
	_multimesh.instance_count = count
	for index in count:
		var icon: Dictionary = selected[index]
		var point: Vector2 = icon.get("point", Vector2.ZERO)
		var color: Color = icon.get("color", Color.WHITE)
		var transform := Transform2D(0.0, point)
		_multimesh.set_instance_transform_2d(index, transform)
		_multimesh.set_instance_color(index, color)
		_instance_ids.append(str(icon.get("id", "")))
		_points.append(point)
	queue_redraw()


func clear() -> void:
	_ensure_multimesh()
	_multimesh.instance_count = 0
	_instance_ids = []
	_points = []
	_overflow = 0
	queue_redraw()


func instance_count() -> int:
	return _instance_ids.size()


func overflow() -> int:
	return _overflow


func hit_id_at(local_point: Vector2) -> String:
	for index in _points.size():
		if _points[index].distance_to(local_point) <= ICON_PX * 0.75:
			return _instance_ids[index]
	return ""


func batch_count() -> int:
	return 1 if instance_count() > 0 else 0


func estimated_draw_calls() -> int:
	return batch_count()
