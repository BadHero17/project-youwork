from flask import Flask
from flask_sqlalchemy import SQLAlchemy

from app.config import Config
from app.routes import init_routes

db = SQLAlchemy()


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    app.register_blueprint(init_routes(db))
    return app