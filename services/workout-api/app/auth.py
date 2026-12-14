from functools import wraps
import jwt
from jwt import PyJWKClient
from flask import current_app, g, jsonify, request
from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import User

_jwks_clients = {}


def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    client = _jwks_clients.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
        _jwks_clients[jwks_url] = client
    return client


def _extract_role(payload: dict) -> str:
    realm_roles = payload.get("realm_access", {}).get("roles", [])
    if "moderator" in realm_roles:
        return "moderator"
    if "premium" in realm_roles:
        return "premium"
    return "free"


def decode_bearer_token() -> dict:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise ValueError("Missing or invalid Authorization header")

    token = auth_header.split(" ", 1)[1].strip()
    jwks_url = current_app.config["KEYCLOAK_JWKS_URL"]
    issuer = current_app.config["KEYCLOAK_ISSUER"]
    expected_client = current_app.config["KEYCLOAK_CLIENT_ID"]

    jwks_client = _get_jwks_client(jwks_url)
    signing_key = jwks_client.get_signing_key_from_jwt(token)

    payload = jwt.decode(token, signing_key.key, algorithms=["RS256"], issuer=issuer if issuer else None, options={"verify_aud": False})

    if expected_client and payload.get("azp") != expected_client:
        raise ValueError("Token authorized party (azp) mismatch")

    return payload


def _sync_user_from_claims(payload: dict) -> User:
    keycloak_id = payload["sub"]
    username = payload.get("preferred_username") or f"user_{keycloak_id[:8]}"
    email = payload.get("email") or f"{username}@youwork.local"
    role = _extract_role(payload)

    existing = User.query.filter(
        or_(
            User.keycloak_id == keycloak_id,
            User.username == username,
            User.email == email
        )
    ).first()

    if existing is not None:
        existing.keycloak_id = keycloak_id
        existing.username = username
        existing.email = email
        existing.role = role
        db.session.commit()
        return existing 

    try:
        stmt = (
            pg_insert(User)
            .values(
                keycloak_id=keycloak_id,
                username=username,
                email=email,
                role=role,
            )
            .on_conflict_do_update(
                index_elements=["keycloak_id"],
                set_={
                    "username": username,
                    "email": email,
                    "role": role,
                },
            )
            .returning(User.id)
        )
        user_id = db.session.execute(stmt).scalar_one()
        db.session.commit()
        return db.session.get(User, user_id)
    except IntegrityError:
        db.session.rollback()
        user = User.query.filter(
            or_(
                User.keycloak_id == keycloak_id,
                User.username == username,
                User.email == email,
            )
        ).first()
        if user is None:
            raise
        user.keycloak_id = keycloak_id
        user.username = username
        user.email = email
        user.role = role
        db.session.commit()
        return user


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            payload = decode_bearer_token()
            user = _sync_user_from_claims(payload)
        except Exception as exc:
            db.session.rollback()
            return jsonify({"error": "Unauthorized", "details": str(exc)}), 401

        g.jwt_payload = payload
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_roles(*allowed_roles):
    def decorator(fn):
        @wraps(fn)
        @require_auth
        def wrapper(*args, **kwargs):
            if g.current_user.role not in allowed_roles:
                return (
                    jsonify(
                        {
                            "error": "Forbidden",
                            "details": f"Requires one of roles: {list(allowed_roles)}",
                        }
                    ),
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator