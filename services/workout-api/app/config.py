import os


class Config:
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "postgresql+psycopg://youwork:youwork_secret@postgres-primary:5432/youwork_db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_size": 5,
        "max_overflow": 10,
    }
    REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
    FEED_CACHE_TTL = int(os.getenv("FEED_CACHE_TTL", "120"))
    CATALOG_CACHE_TTL = int(os.getenv("CATALOG_CACHE_TTL", "300"))
    RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/%2F")
    RABBITMQ_EXCHANGE = os.getenv("RABBITMQ_EXCHANGE", "youwork.events")
    RABBITMQ_QUEUE = os.getenv("RABBITMQ_QUEUE", "youwork.events.worker")
    ELASTICSEARCH_URL = os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200")
    ES_POSTS_INDEX = os.getenv("ES_POSTS_INDEX", "posts")
    KEYCLOAK_JWKS_URL = os.getenv("KEYCLOAK_JWKS_URL", "http://keycloak:8080/realms/youwork/protocol/openid-connect/certs")
    KEYCLOAK_ISSUER = os.getenv("KEYCLOAK_ISSUER", "http://localhost:8080/realms/youwork")
    KEYCLOAK_CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "youwork-client")
    FREE_POST_LIMIT = int(os.getenv("FREE_POST_LIMIT", "10"))