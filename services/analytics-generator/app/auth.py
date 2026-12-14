from functools import wraps
import jwt
from jwt import PyJWKClient
from flask import current_app, g, jsonify, request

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


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401

        token = auth_header.split(" ", 1)[1].strip()
        try:
            jwks_client = _get_jwks_client(current_app.config["KEYCLOAK_JWKS_URL"])
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(token, signing_key.key, algorithms=["RS256"], issuer=current_app.config["KEYCLOAK_ISSUER"] or None, options={"verify_aud": False})
            expected_client = current_app.config["KEYCLOAK_CLIENT_ID"]
            if expected_client and payload.get("azp") != expected_client:
                raise ValueError("Token authorized party (azp) mismatch")
        except Exception as exc:
            return jsonify({"error": "Unauthorized", "details": str(exc)}), 401

        g.keycloak_id = payload["sub"]
        g.username = payload.get("preferred_username")
        g.role = _extract_role(payload)
        return fn(*args, **kwargs)

    return wrapper