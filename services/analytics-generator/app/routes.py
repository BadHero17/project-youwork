import socket
from flask import Blueprint, g, jsonify
from sqlalchemy import text

from app.auth import require_auth

analytics_bp = Blueprint("analytics", __name__)


def init_routes(db):
    @analytics_bp.get("/health")
    def health():
        in_recovery = db.session.execute(text("SELECT pg_is_in_recovery()")).scalar()
        replica_ip = db.session.execute(text("SELECT inet_server_addr()::text")).scalar()
        return (
            jsonify(
                {
                    "status": "ok",
                    "service": "analytics-generator",
                    "replica": socket.gethostname(),
                    "postgres_in_recovery": bool(in_recovery),
                    "postgres_replica_ip": replica_ip,
                }
            ),
            200,
        )

    @analytics_bp.get("/api/v1/analytics/summary")
    @require_auth
    def get_summary():
        row = db.session.execute(
            text(
                """
                SELECT
                    COUNT(DISTINCT p.id) AS total_workouts,
                    COUNT(ws.id) AS total_sets,
                    COALESCE(SUM(ws.reps), 0) AS total_reps,
                    COALESCE(SUM(ws.reps * ws.weight_kg), 0) AS total_volume_kg
                FROM users u
                LEFT JOIN posts p ON p.user_id = u.id
                LEFT JOIN workout_sets ws ON ws.post_id = p.id
                WHERE u.keycloak_id = :keycloak_id
                """
            ),
            {"keycloak_id": g.keycloak_id},
        ).mappings().first()

        return (
            jsonify(
                {
                    "username": g.username,
                    "role": g.role,
                    "served_by_replica": socket.gethostname(),
                    "total_workouts": int(row["total_workouts"]),
                    "total_sets": int(row["total_sets"]),
                    "total_reps": int(row["total_reps"]),
                    "total_volume_kg": float(row["total_volume_kg"]),
                }
            ),
            200,
        )

    return analytics_bp