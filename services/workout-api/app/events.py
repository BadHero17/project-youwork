import json
import logging
import threading
import time
import uuid
import pika
import redis
from elasticsearch import Elasticsearch
from flask import Flask, current_app
from app.extensions import db
from app.models import Subscription

logger = logging.getLogger(__name__)

def _publish_message(routing_key: str, message: dict) -> str:
    rabbitmq_url = current_app.config["RABBITMQ_URL"]
    exchange = current_app.config["RABBITMQ_EXCHANGE"]

    params = pika.URLParameters(rabbitmq_url)
    connection = pika.BlockingConnection(params)
    try:
        channel = connection.channel()
        channel.exchange_declare(exchange=exchange, exchange_type="topic", durable=True)
        channel.basic_publish(
            exchange=exchange,
            routing_key=routing_key,
            body=json.dumps(message),
            properties=pika.BasicProperties(delivery_mode=2, content_type="application/json", message_id=message["event_id"])
        )
    finally:
        connection.close()
    return message["event_id"]



def publish_post_event(event_type: str, post_payload: dict) -> str:
    event_id = str(uuid.uuid4())
    message = {
        "event_id": event_id,
        "event_type": event_type,
        "post": post_payload
    }

    try:
        _publish_message(event_type, message)
        logger.info("Published RabbitMQ event [id=%s, type=%s, post_id=%s]", event_id, event_type, post_payload["id"])
    except Exception as exc:
        logger.error("Failed to publish %s event: %s", event_type, exc)
    return event_id


def publish_exercises_updated() -> str:
    event_id = str(uuid.uuid4())
    message = {
        "event_id": event_id,
        "event_type": "exercises.updated"
    }
    try:
        _publish_message("exercises.updated", message)
        logger.info("Published RabbitMQ event [id=%s, type=exercises.updated]", event_id)
    except Exception as exc:
        logging.error("Failed to publish exercises.updated event: %s", exc)
    return event_id

def ensure_es_index(es: Elasticsearch, index_name: str) -> None:
    if not es.indices.exists(index=index_name):
        es.indices.create(
            index=index_name,
            mappings={
                "properties": {
                    "post_id": {"type": "integer"},
                    "user_id": {"type": "integer"},
                    "author_username": {"type": "keyword"},
                    "title": {"type": "text"},
                    "notes": {"type": "text"},
                    "exercises": {"type": "text"},
                    "workout_date": {"type": "date"},
                }
            },
        )

def _process_event(app: Flask, r: redis.Redis, es: Elasticsearch, payload: dict) -> None:
    event_id = payload.get("event_id")
    event_type = payload.get("event_type")

    if not event_id or not event_type:
        return

    # Atomic idempotency guard (24-hour TTL)
    acquired = r.set(f"processed_event:{event_id}", "1", nx=True, ex=86400)
    if not acquired:
        logger.info("Skipping already-processed event [id=%s]", event_id)
        return

    if event_type == "exercises.updated":
        r.delete("catalog:exercises")
        logger.info("Invalidated Redis catalog:exercises [event_id=%s]", event_id)
        return

    post = payload["post"] or {}
    post_id = post.get("id")
    author_id = post.get("user_id")

    # 1. Invalidate Redis feed entries for all subscribed friends
    if author_id is not None:
        with app.app_context():
            follower_rows = (db.session.query(Subscription.follower_id).filter(Subscription.followee_id == author_id).all())
            db.session.remove()

        keys_to_delete = [f"feed:user:{row.follower_id}" for row in follower_rows]
        if keys_to_delete:
            r.delete(*keys_to_delete)
        logger.info("Invalidated %d follower feed cache keys for author_id=%s [event_id=%s]", len(keys_to_delete), author_id, event_id)

    # 2. Synchronize Elasticsearch fuzzy search index
    index_name = app.config["ES_POSTS_INDEX"]
    ensure_es_index(es, index_name)

    if event_type in ("post.created", "post.updated") and post_id is not None:
        exercise_names = list(
            {
                s["exercise_name"]
                for s in post.get("sets", [])
                if s.get("exercise_name")
            }
        )
        doc = {
            "post_id": post_id,
            "user_id": author_id,
            "author_username": post.get("author_username"),
            "title": post.get("title", ""),
            "notes": post.get("notes") or "",
            "exercises": exercise_names,
            "workout_date": post.get("workout_date"),
        }
        es.index(index=index_name, id=str(post_id), document=doc, refresh="wait_for")
        logger.info("Indexed post_id=%s in Elasticsearch [event_id=%s]", post_id, event_id)

    elif event_type == "post.deleted" and post_id is not None:
        es.delete(index=index_name, id=str(post_id), ignore=[404], refresh="wait_for")
        logger.info("Removed post_id=%s from Elasticsearch [event_id=%s]", post_id, event_id)

def _consumer_loop(app: Flask) -> None:
    rabbitmq_url = app.config["RABBITMQ_URL"]
    exchange = app.config["RABBITMQ_EXCHANGE"]
    queue_name = app.config["RABBITMQ_QUEUE"]
    redis_url = app.config["REDIS_URL"]
    es_url = app.config["ELASTICSEARCH_URL"]

    while True:
        try:
            r = redis.Redis.from_url(redis_url, decode_responses=True)
            es = Elasticsearch(es_url, request_timeout=5)
            connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
            channel = connection.channel()

            channel.exchange_declare(exchange=exchange, exchange_type="topic", durable=True)
            channel.queue_declare(queue=queue_name, durable=True)
            channel.queue_bind(exchange=exchange, queue=queue_name, routing_key="post.*")
            channel.queue_bind(exchange=exchange, queue=queue_name, routing_key="exercises.*")
            channel.basic_qos(prefetch_count=10)

            def on_message(ch, method, properties, body):
                try:
                    data = json.loads(body.decode("utf-8"))
                    _process_event(app, r, es, data)
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except Exception as exc:
                    logger.exception("Error processing RabbitMQ message: %s", exc)
                    # Roll back idempotency key if processing failed mid-flight so retry succeeds
                    try:
                        event_id = json.loads(body.decode("utf-8")).get("event_id")
                        if event_id:
                            r.delete(f"processed_event:{event_id}")
                    except Exception:
                        pass
                    ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
                    time.sleep(1)

            logger.info("RabbitMQ consumer connected and listening on queue '%s'", queue_name)
            channel.basic_consume(queue=queue_name, on_message_callback=on_message)
            channel.start_consuming()
        except Exception as exc:
            logger.warning("RabbitMQ consumer disconnected (%s); retrying in 3s...", exc)
            time.sleep(3)

def start_event_consumer(app: Flask) -> None:
    thread = threading.Thread(
        target=_consumer_loop,
        args=(app,),
        name="rabbitmq-event-consumer",
        daemon=True,
    )
    thread.start()