from flask import Blueprint, jsonify, request
from sqlalchemy.exc import IntegrityError

from app.auth import require_roles
from app.events import publish_exercises_updated, publish_post_event
from app.extensions import db
from app.models import Exercise, Post, PostComment

moderator_bp = Blueprint("moderator", __name__, url_prefix="/api/v1/moderator")


@moderator_bp.delete("/posts/<int:post_id>")
@require_roles("moderator")
def moderate_delete_post(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404

    payload = {"id": post.id, "user_id": post.user_id}
    db.session.delete(post)
    db.session.commit()

    publish_post_event("post.deleted", payload)
    return jsonify({"deleted": True, "post_id": post_id, "moderated": True}), 200


@moderator_bp.delete("/comments/<int:comment_id>")
@require_roles("moderator")
def moderate_delete_comment(comment_id: int):
    comment = db.session.get(PostComment, comment_id)
    if not comment:
        return jsonify({"error": "Comment not found"}), 404

    db.session.delete(comment)
    db.session.commit()
    return jsonify({"deleted": True, "comment_id": comment_id, "moderated": True}), 200


@moderator_bp.post("/exercises")
@require_roles("moderator")
def create_exercise():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    muscle_group = (data.get("muscle_group") or "").strip()
    equipment = (data.get("equipment") or "").strip() or None

    if not name or not muscle_group:
        return jsonify({"error": "name and muscle_group are required"}), 400

    exercise = Exercise(name=name, muscle_group=muscle_group, equipment=equipment, is_active=True)
    db.session.add(exercise)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": f"Exercise '{name}' already exists"}), 409

    publish_exercises_updated()
    return jsonify(exercise.to_dict()), 201


@moderator_bp.put("/exercises/<int:exercise_id>")
@require_roles("moderator")
def update_exercise(exercise_id: int):
    exercise = db.session.get(Exercise, exercise_id)
    if not exercise:
        return jsonify({"error": "Exercise not found"}), 404

    data = request.get_json(silent=True) or {}
    if "name" in data and (data["name"] or "").strip():
        exercise.name = data["name"].strip()
    if "muscle_group" in data and (data["muscle_group"] or "").strip():
        exercise.muscle_group = data["muscle_group"].strip()
    if "equipment" in data:
        exercise.equipment = (data["equipment"] or "").strip() or None
    if "is_active" in data:
        exercise.is_active = bool(data["is_active"])

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Duplicate exercise name"}), 409

    publish_exercises_updated()
    return jsonify(exercise.to_dict()), 200