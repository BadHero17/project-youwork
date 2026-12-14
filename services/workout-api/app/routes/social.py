from flask import Blueprint, g, jsonify, request
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import joinedload

from app.auth import require_auth
from app.extensions import db, get_redis
from app.models import Post, PostComment, PostLike, Subscription, User

social_bp = Blueprint("social", __name__, url_prefix="/api/v1")


@social_bp.post("/users/<int:followee_id>/subscribe")
@require_auth
def subscribe_user(followee_id: int):
    follower_id = g.current_user.id
    if follower_id == followee_id:
        return jsonify({"error": "Cannot subscribe to yourself"}), 400

    target = db.session.get(User, followee_id)
    if not target:
        return jsonify({"error": "Target user not found"}), 404

    stmt = (pg_insert(Subscription).values(follower_id=follower_id, followee_id=followee_id).on_conflict_do_nothing(index_elements=["follower_id", "followee_id"]))
    result = db.session.execute(stmt)
    db.session.commit()
    get_redis().delete(f"feed:user:{follower_id}")

    return (
        jsonify(
            {
                "subscribed": True,
                "followee_id": followee_id,
                "newly_created": result.rowcount == 1,
            }
        ),
        201 if result.rowcount == 1 else 200,
    )


@social_bp.delete("/users/<int:followee_id>/subscribe")
@require_auth
def unsubscribe_user(followee_id: int):
    deleted = Subscription.query.filter_by(follower_id=g.current_user.id, followee_id=followee_id).delete()
    db.session.commit()
    get_redis().delete(f"feed:user:{g.current_user.id}")
    return jsonify({"subscribed": False, "removed": deleted == 1}), 200


@social_bp.get("/users/me/subscriptions")
@require_auth
def list_subscriptions():
    following = (db.session.query(User).join(Subscription, Subscription.followee_id == User.id).filter(Subscription.follower_id == g.current_user.id).all())
    return jsonify([{"id": u.id, "username": u.username} for u in following]), 200


@social_bp.post("/posts/<int:post_id>/like")
@require_auth
def like_post(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404

    stmt = (pg_insert(PostLike).values(user_id=g.current_user.id, post_id=post_id).on_conflict_do_nothing(index_elements=["user_id", "post_id"]))
    insert_result = db.session.execute(stmt)

    if insert_result.rowcount == 1:
        updated_count = db.session.execute(
            text(
                "UPDATE posts SET likes_count = likes_count + 1 "
                "WHERE id = :post_id RETURNING likes_count"
            ),
            {"post_id": post_id},
        ).scalar_one()
        db.session.commit()
        return jsonify({"liked": True, "already_liked": False, "likes_count": updated_count}), 201

    db.session.commit()
    db.session.refresh(post)
    return jsonify({"liked": True, "already_liked": True, "likes_count": post.likes_count}), 200


@social_bp.delete("/posts/<int:post_id>/like")
@require_auth
def unlike_post(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404

    deleted = PostLike.query.filter_by(user_id=g.current_user.id, post_id=post_id).delete()
    if deleted == 1:
        updated_count = db.session.execute(
            text(
                "UPDATE posts SET likes_count = GREATEST(likes_count - 1, 0) "
                "WHERE id = :post_id RETURNING likes_count"
            ),
            {"post_id": post_id},
        ).scalar_one()
    else:
        updated_count = post.likes_count

    db.session.commit()
    return jsonify({"liked": False, "likes_count": updated_count}), 200


@social_bp.post("/posts/<int:post_id>/comments")
@require_auth
def add_comment(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content or len(content) > 500:
        return jsonify({"error": "content is required (1..500 chars)"}), 400

    comment = PostComment(post_id=post_id, user_id=g.current_user.id, content=content)
    db.session.add(comment)
    db.session.commit()
    return jsonify(comment.to_dict()), 201


@social_bp.get("/posts/<int:post_id>/comments")
@require_auth
def list_comments(post_id: int):
    post = db.session.get(Post, post_id)
    if not post:
        return jsonify({"error": "Post not found"}), 404

    comments = (
        PostComment.query.options(joinedload(PostComment.author))
        .filter_by(post_id=post_id)
        .order_by(PostComment.created_at.asc())
        .all()
    )
    return jsonify([c.to_dict() for c in comments]), 200