import logging
import socket
from flask import Flask, jsonify

from app.config import Config
from app.events import start_event_consumer
from app.extensions import db
from app.routes import moderator_bp, social_bp, workouts_bp

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)
    db.init_app(app)
    app.register_blueprint(workouts_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(moderator_bp)

    start_event_consumer(app)

    @app.get("/health")
    def health():
        return (
            jsonify(
                {
                    "status": "ok",
                    "service": "workout-api-app",
                    "replica": socket.gethostname(),
                }
            ),
            200,
        )

    return app