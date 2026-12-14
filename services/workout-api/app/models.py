from datetime import datetime, timezone
from app.extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    keycloak_id = db.Column(db.String(64), unique=True, nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    age = db.Column(db.Integer, nullable=True)
    role = db.Column(db.String(20), nullable=False, default="free")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    posts = db.relationship("Post", back_populates="author", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "keycloak_id": self.keycloak_id,
            "username": self.username,
            "email": self.email,
            "age": self.age,
            "role": self.role,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Exercise(db.Model):
    __tablename__ = "exercises"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    muscle_group = db.Column(db.String(50), nullable=False)
    equipment = db.Column(db.String(50), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "muscle_group": self.muscle_group,
            "equipment": self.equipment,
            "is_active": self.is_active,
        }


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    workout_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    likes_count = db.Column(db.Integer, nullable=False, default=0)
    author = db.relationship("User", back_populates="posts")
    sets = db.relationship("WorkoutSet", back_populates="post", cascade="all, delete-orphan", order_by="WorkoutSet.set_number")
    comments = db.relationship("PostComment", back_populates="post", cascade="all, delete-orphan", order_by="PostComment.created_at")

    def to_dict(self, include_details=True):
        data = {
            "id": self.id,
            "user_id": self.user_id,
            "author_username": self.author.username if self.author else None,
            "title": self.title,
            "notes": self.notes,
            "workout_date": self.workout_date.isoformat() if self.workout_date else None,
            "likes_count": self.likes_count,
        }
        if include_details:
            data["sets"] = [s.to_dict() for s in self.sets]
            data["comments_count"] = len(self.comments)
        return data


class WorkoutSet(db.Model):
    __tablename__ = "workout_sets"

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    exercise_id = db.Column(db.Integer, db.ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False)
    set_number = db.Column(db.Integer, nullable=False)
    reps = db.Column(db.Integer, nullable=False)
    weight_kg = db.Column(db.Numeric(6, 2), nullable=False)
    post = db.relationship("Post", back_populates="sets")
    exercise = db.relationship("Exercise")

    def to_dict(self):
        return {
            "id": self.id,
            "exercise_id": self.exercise_id,
            "exercise_name": self.exercise.name if self.exercise else None,
            "muscle_group": self.exercise.muscle_group if self.exercise else None,
            "set_number": self.set_number,
            "reps": self.reps,
            "weight_kg": float(self.weight_kg),
        }


class Subscription(db.Model):
    __tablename__ = "subscriptions"

    follower_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    followee_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class PostLike(db.Model):
    __tablename__ = "post_likes"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class PostComment(db.Model):
    __tablename__ = "post_comments"

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    content = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    post = db.relationship("Post", back_populates="comments")
    author = db.relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "post_id": self.post_id,
            "user_id": self.user_id,
            "author_username": self.author.username if self.author else None,
            "content": self.content,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }