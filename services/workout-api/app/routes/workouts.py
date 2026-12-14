import json
import time
from datetime import datetime
from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy.orm import joinedload

from app.auth import require_auth
from app.events import ensure_es_index, publish_post_event
from app.extensions import db, get_es, get_redis
from app.models import Exercise, Post, Subscription, User, WorkoutSet

workouts_bp = Blueprint("workouts", __name__, url_prefix="/api/v1")


@workouts_bp.get("/users/me")
@require_auth
def get_me():
    return jsonify(g.current_user.to_dict()), 200


@workouts_bp.patch("/users/me")
@require_auth
def update_me():
    data = request.get_json(silent=True) or {}
    if "age" in data:
        age = data["age"]
        if age is not None and (not isinstance(age, int) or age < 10 or age > 120):
            return jsonify({"error": "Introduce real age"}), 400
        g.current_user.age = age
    db.session.commit()
    return jsonify(g.current_user.to_dict()), 200


@workouts_bp.get("/users")
@require_auth
def list_users():
    users = User.query.order_by(User.id.asc()).all()
    return jsonify([{"id": u.id, "username": u.username, "role": u.role} for u in users]), 200


@workouts_bp.get("/exercises")
@require_auth
def list_exercises():
    include_inactive = (
        request.args.get("include_inactive", "false").lower() == "true"
        and g.current_user.role == "moderator"
    )

    # Don't cache special requests
    if include_inactive:
        exercises = Exercise.query.order_by(Exercise.muscle_group, Exercise.name).all()
        return jsonify([e.to_dict() for e in exercises]), 200

    r = get_redis()
    cache_key = "catalog:exercises"
    lock_key = "lock:catalog:exercises"

    # Check if exercises are cached already
    cached = r.get(cache_key)
    if cached is not None:
        return jsonify(json.loads(cached)), 200

    # If they aren't, check the lock of the exercise catalog. If no one has it, aquire and load the cache
    if r.set(lock_key, "1", nx=True, ex=5):
        try:
            exercises = (Exercise.query.filter_by(is_active=True).order_by(Exercise.muscle_group, Exercise.name).all())
            payload = [e.to_dict() for e in exercises]
            r.set(cache_key, json.dumps(payload), ex=current_app.config["CATALOG_CACHE_TTL"])
            return jsonify(payload),  200
        finally:
            r.delete(lock_key)

    # If someone else has the key, wait until they populate the cache
    for _ in range(10):
        time.sleep(0.05)
        cached = r.get(cache_key)
        if cached is not None:
            return jsonify(json.loads(cached)), 200

    # if the cache wasn't populated in a short time, return uncached response
    exercises = (Exercise.query.filter_by(is_active=True).order_by(Exercise.muscle_group, Exercise.name).all())
    return jsonify([e.to_dict() for e in exercises]), 200


def _validate_and_build_sets(raw_sets: list) -> list[WorkoutSet]:
    if not isinstance(raw_sets, list) or len(raw_sets) == 0:
        raise ValueError("A workout post must include at least one set in 'sets'")

    built_sets = []
    for idx, item in enumerate(raw_sets, start=1):
        exercise_id = item.get("exercise_id")
        reps = item.get("reps")
        weight_kg = item.get("weight_kg", 0)
        set_number = item.get("set_number", idx)

        if not exercise_id or not isinstance(reps, int) or reps <= 0:
            raise ValueError(f"Invalid exercise_id or reps on set #{idx}")
        if weight_kg is None or float(weight_kg) < 0:
            raise ValueError(f"Invalid weight_kg on set #{idx}")

        exercise = db.session.get(Exercise, exercise_id)
        if not exercise or not exercise.is_active:
            raise ValueError(f"Exercise {exercise_id} does not exist or is inactive")

        built_sets.append(WorkoutSet(exercise_id=exercise_id, set_number=set_number, reps=reps, weight_kg=weight_kg))
    return built_sets


@workouts_bp.post("/posts")
@require_auth
def create_post():
    user = g.current_user
    if user.role == "free":
        limit = current_app.config["FREE_POST_LIMIT"]
        existing_count = Post.query.filter_by(user_id=user.id).count()
        if existing_count >= limit:
            return (
                jsonify(
                    {
                        "error": "Free tier workout post limit reached",
                        "limit": limit,
                        "upgrade_hint": "Upgrade to premium for unlimited workouts",
                    }
                ),
                403,
            )

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title or len(title) > 150:
        return jsonify({"error": "title is required (1..150 chars)"}), 400

    workout_date = None
    if data.get("workout_date"):
        try:
            workout_date = datetime.fromisoformat(data["workout_date"])
        except ValueError:
            return jsonify({"error": "workout_date must be ISO-8601 formatted"}), 400

    try:
        workout_sets = _validate_and_build_sets(data.get("sets", []))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    post = Post(user_id=user.id, title=title, notes=data.get("notes"), sets=workout_sets)
    if workout_date:
        post.workout_date = workout_date

    db.session.add(post)
    db.session.commit()

    payload = post.to_dict()
    publish_post_event("post.created", payload)
    return jsonify(payload), 201


@workouts_bp.get("/posts")
@require_auth
def list_posts():
    query = Post.query.options(joinedload(Post.author), joinedload(Post.sets).joinedload(WorkoutSet.exercise), joinedload(Post.comments))
    user_id = request.args.get("user_id", type=int)
    if user_id:
        query = query.filter_by(user_id=user_id)

    posts = query.order_by(Post.workout_date.desc(), Post.id.desc()).limit(50).all()
    return jsonify([p.to_dict() for p in posts]), 200


@workouts_bp.get("/posts/<int:post_id>")
@require_auth
def get_post(post_id: int):
    post = (
        Post.query.options(joinedload(Post.author), joinedload(Post.sets).joinedload(WorkoutSet.exercise), joinedload(Post.comments))
        .filter_by(id=post_id)
        .first()
    )
    if not post:
        return jsonify({"error": "Post not found"}), 404
    return jsonify(post.to_dict()), 200


@workouts_bp.put("/posts/<int:post_id>")
@require_auth
def update_post(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404
    if post.user_id != g.current_user.id:
        return jsonify({"error": "Forbidden: you can only edit your own posts"}), 403

    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = (data["title"] or "").strip()
        if not title or len(title) > 150:
            return jsonify({"error": "title must be [1..150] chars"}), 400
        post.title = title

    if "notes" in data:
        post.notes = data["notes"]

    if "sets" in data:
        try:
            new_sets = _validate_and_build_sets(data["sets"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        post.sets.clear()
        post.sets.extend(new_sets)

    db.session.commit()
    payload = post.to_dict()
    publish_post_event("post.updated", payload)
    return jsonify(payload), 200


@workouts_bp.delete("/posts/<int:post_id>")
@require_auth
def delete_post(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404
    if post.user_id != g.current_user.id:
        return jsonify({"error": "Forbidden: you can only delete your own posts"}), 403

    payload = {"id": post.id, "user_id": post.user_id}
    db.session.delete(post)
    db.session.commit()

    publish_post_event("post.deleted", payload)
    return jsonify({"deleted": True, "post_id": post_id}), 200


def _query_user_feed_from_db(user_id: int) -> list[dict]:
    followee_subq = db.session.query(Subscription.followee_id).filter(
        Subscription.follower_id == user_id
    )
    posts = (
        Post.query.options(joinedload(Post.author), joinedload(Post.sets).joinedload(WorkoutSet.exercise), joinedload(Post.comments))
        .filter(Post.user_id.in_(followee_subq))
        .order_by(Post.workout_date.desc(), Post.id.desc())
        .limit(50)
        .all()
    )
    return [p.to_dict() for p in posts]


@workouts_bp.get("/feed")
@require_auth
def get_feed():
    user_id = g.current_user.id
    r = get_redis()
    cache_key = f"feed:user:{user_id}"
    lock_key = f"lock:feed:{user_id}"

    # If cahced, return directly
    cached = r.get(cache_key)
    if cached is not None:
        return jsonify({"source": "redis-cache", "items": json.loads(cached)}), 200

    # If not cached, try to aquire redis lock and save to cache
    if r.set(lock_key, "1", nx=True, ex=5):
        try:
            items = _query_user_feed_from_db(user_id)
            r.set(cache_key, json.dumps(items), ex=current_app.config["FEED_CACHE_TTL"])
            return jsonify({"source": "postgress-primary", "items": items}), 200
        finally:
            r.delete(lock_key)

    # If someone else has the lock, wait for them to load the results in cache a bit
    for _ in range(10):
        time.sleep(0.05)
        cached = r.get(cache_key)
        if cached is not None:
            return jsonify({"source": "redis-cache", "items": json.loads(cached)}), 200

    # If someone else has the lock but they don't upload to cache quickly - send data from the db
    # and don't write anything to cache
    items = _query_user_feed_from_db(user_id)
    return jsonify({"source": "postgres-primary", "items": items}), 200


@workouts_bp.get("/posts/search")
@require_auth
def search_posts():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"error": "Query parameter 'q' is required"}), 400

    es = get_es()
    index_name = current_app.config["ES_POSTS_INDEX"]
    ensure_es_index(es, index_name)

    resp = es.search(
        index=index_name,
        query={
            "multi_match": {
                "query": q,
                "fields": ["title^3", "exercises^2", "notes"],
                "fuzziness": "AUTO",
                "prefix_length": 1,
            }
        },
        size=25,
    )

    hits = []
    for hit in resp["hits"]["hits"]:
        src = hit["_source"]
        src["score"] = hit["_score"]
        hits.append(src)

    return jsonify({"query": q, "total": len(hits), "hits": hits}), 200