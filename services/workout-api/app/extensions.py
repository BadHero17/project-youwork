import redis
from elasticsearch import Elasticsearch
from flask import current_app
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

_redis_clients: dict[str, redis.Redis] = {}
_es_clients: dict[str, Elasticsearch] = {}


def get_redis() -> redis.Redis:
    url = current_app.config["REDIS_URL"]
    client = _redis_clients.get(url)
    if client is None:
        client = redis.Redis.from_url(url, decode_responses=True)
        _redis_clients[url] = client
    return client


def get_es() -> Elasticsearch:
    url = current_app.config["ELASTICSEARCH_URL"]
    client = _es_clients.get(url)
    if client is None:
        client = Elasticsearch(url, request_timeout=5)
        _es_clients[url] = client
    return client