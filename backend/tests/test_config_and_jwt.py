"""S30 / TG-1: characterization of settings validators and JWT edge cases (tests only)."""
import base64
import json
import os
import re
import secrets
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.security import create_access_token, decode_access_token

ME_URL = "/api/v1/auth/me"


def _make_settings(monkeypatch, **env):
    for key in ("SECRET_KEY", "ENVIRONMENT", "AUTH_RATE_LIMIT_PER_MINUTE", "CORS_ORIGINS"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


# --- Settings validators (SEC-F01 regression) -------------------------------------------------

def test_secret_key_shorter_than_32_chars_is_rejected(monkeypatch):
    with pytest.raises(ValidationError, match="at least 32 characters"):
        _make_settings(monkeypatch, SECRET_KEY="x" * 31)


def test_secret_key_of_exactly_32_chars_is_accepted(monkeypatch):
    assert _make_settings(monkeypatch, SECRET_KEY="x" * 32).SECRET_KEY == "x" * 32


def test_short_secret_key_is_rejected_in_every_environment(monkeypatch):
    with pytest.raises(ValidationError):
        _make_settings(monkeypatch, SECRET_KEY="short", ENVIRONMENT="production")


def test_default_secret_key_is_accepted_outside_production(monkeypatch):
    cfg = _make_settings(monkeypatch)
    assert "change-in-production" in cfg.SECRET_KEY
    assert cfg.ENVIRONMENT == "development"


def test_default_secret_key_is_rejected_in_production(monkeypatch):
    with pytest.raises(ValidationError, match="not allowed in production"):
        _make_settings(monkeypatch, ENVIRONMENT="production")


@pytest.mark.parametrize("env_value", ["PRODUCTION", " production ", "Production"])
def test_production_check_ignores_case_and_surrounding_whitespace(monkeypatch, env_value):
    with pytest.raises(ValidationError, match="not allowed in production"):
        _make_settings(monkeypatch, ENVIRONMENT=env_value)


def test_custom_secret_key_is_accepted_in_production(monkeypatch):
    custom_key = "Yq3vK8pZ1mN7rT0wX5sL2dF9gH4jB6cV"  # shape of secrets.token_urlsafe(24)
    cfg = _make_settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=custom_key)
    assert cfg.ENVIRONMENT == "production"


def test_secret_key_containing_marker_is_rejected_in_production_even_if_custom(monkeypatch):
    # The production guard is a substring check on "change-in-production".
    with pytest.raises(ValidationError, match="not allowed in production"):
        marker_key = "my-own-but-change-in-production-" + "k" * 10
        _make_settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=marker_key)


# --- SEC-F05 (#142): keys published in the repository -----------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
# Values that were published in versioned files and later removed: still readable in the git history.
HISTORICAL_PUBLISHED_KEYS = [
    "menu-design-production-secret-key-must-be-changed-in-prod-min-32-chars!",  # docker-compose.yml fallback
    "sostituisci_con_chiave_casuale_segreta_minimo_32_caratteri!",  # docs/DEPLOYMENT_DOCKER_EXTERNAL.md
    "replace_with_a_random_secret_key_at_least_32_characters!",  # docs/DEPLOYMENT_DOCKER_EXTERNAL.md
]
HISTORICAL_COMPOSE_FALLBACK_KEY = HISTORICAL_PUBLISHED_KEYS[0]
_KEY_VALUE = r"""["']?([^\s"'`$<>{}]+)["']?"""


def _published_keys_in_repo() -> list:
    """Every concrete SECRET_KEY value assigned in a tracked file (docs included, tests excluded)."""
    files = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout
    keys = set()
    for rel in files.splitlines():
        if rel.startswith("backend/tests/"):
            continue
        try:
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        if "SECRET_KEY" not in text:
            continue
        keys.update(re.findall(r"SECRET_KEY\s*(?::\s*str\s*)?=\s*" + _KEY_VALUE, text))
        keys.update(re.findall(r"\$\{SECRET_KEY:-([^}]+)\}", text))
    return sorted(k for k in keys if len(k) >= 8)


def test_published_key_scan_finds_the_known_placeholders():
    keys = _published_keys_in_repo()
    # Guards the scan itself: the config default and both env example placeholders are found.
    for expected in (Settings.model_fields["SECRET_KEY"].default,
                     "generate_a_secure_random_string_at_least_32_characters_long!",
                     "CHANGEME_GENERATE_WITH_OPENSSL_RAND_HEX_32_MIN_32_CHARS!"):
        assert expected in keys, keys


@pytest.mark.parametrize("key", _published_keys_in_repo() + HISTORICAL_PUBLISHED_KEYS)
def test_every_repository_published_key_is_rejected_in_production(monkeypatch, key):
    # Values shorter than 32 characters fail the length rule instead; either way production refuses them.
    with pytest.raises(ValidationError):
        _make_settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=key)


@pytest.mark.parametrize("key", [
    "CHANGEME" + "x" * 30,
    "please-generate-me-" + "y" * 20,
    "placeholder-" + "z" * 30,
    "Replace-Me-Please-" + "q" * 20,
    "sostituisci-" + "w" * 30,
    "  " + HISTORICAL_COMPOSE_FALLBACK_KEY + "  ",
])
def test_placeholder_looking_keys_are_rejected_in_production(monkeypatch, key):
    with pytest.raises(ValidationError, match="not allowed in production"):
        _make_settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=key)


def test_generated_hex_key_is_accepted_in_production(monkeypatch):
    key = secrets.token_hex(32)
    cfg = _make_settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=key)
    assert cfg.SECRET_KEY == key


def test_compose_file_has_no_fallback_for_secrets():
    text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "${SECRET_KEY:-" not in text
    assert "${POSTGRES_PASSWORD:-" not in text


@pytest.mark.parametrize("value", ["0", "-5"])
def test_rate_limit_per_minute_below_one_is_rejected(monkeypatch, value):
    with pytest.raises(ValidationError, match="must be >= 1"):
        _make_settings(monkeypatch, AUTH_RATE_LIMIT_PER_MINUTE=value)


def test_cors_origin_list_strips_whitespace_and_drops_empty_entries(monkeypatch):
    cfg = _make_settings(monkeypatch, CORS_ORIGINS=" https://a.example , ,https://b.example,")
    assert cfg.cors_origin_list == ["https://a.example", "https://b.example"]


def test_cors_origin_list_empty_string_gives_no_origins(monkeypatch):
    assert _make_settings(monkeypatch, CORS_ORIGINS="").cors_origin_list == []


# --- JWT helpers -------------------------------------------------------------------------------

def _b64(data: dict) -> str:
    data = {k: int(v.timestamp()) if isinstance(v, datetime) else v for k, v in data.items()}
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _encode(payload: dict, key=None, algorithm=None) -> str:
    return jwt.encode(payload, key or settings.SECRET_KEY, algorithm=algorithm or settings.ALGORITHM)


def _payload(sub="1", **extra) -> dict:
    now = datetime.now(timezone.utc)
    payload = {"sub": sub, "iat": now, "exp": now + timedelta(minutes=5)}
    payload.update(extra)
    return payload


def test_create_and_decode_roundtrip():
    payload = decode_access_token(create_access_token(subject=42))
    assert payload is not None
    assert payload["sub"] == "42"
    assert payload["exp"] > payload["iat"]


def test_default_token_lifetime_follows_settings():
    payload = decode_access_token(create_access_token(subject=1))
    lifetime = payload["exp"] - payload["iat"]
    assert abs(lifetime - settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60) <= 2


def test_decode_returns_none_for_garbage():
    assert decode_access_token("not-a-jwt") is None
    assert decode_access_token("") is None


def test_expired_token_is_rejected(client, auth_headers):
    token = create_access_token(subject=1, expires_delta=timedelta(seconds=-10))
    assert decode_access_token(token) is None
    assert client.get(ME_URL, headers=_bearer(token)).status_code == 401


def test_token_signed_with_other_secret_is_rejected(client, auth_headers):
    token = _encode(_payload(), key="another-secret-key-with-more-than-32-characters")
    assert client.get(ME_URL, headers=_bearer(token)).status_code == 401


def test_tampered_payload_is_rejected(client, auth_headers):
    valid = auth_headers["Authorization"].split(" ", 1)[1]
    header, _payload_part, signature = valid.split(".")
    forged = f"{header}.{_b64(_payload(sub='999'))}.{signature}"
    assert client.get(ME_URL, headers=_bearer(forged)).status_code == 401


def test_tampered_signature_is_rejected(client, auth_headers):
    valid = auth_headers["Authorization"].split(" ", 1)[1]
    header, payload_part, signature = valid.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    assert client.get(ME_URL, headers=_bearer(f"{header}.{payload_part}.{flipped}")).status_code == 401


def test_alg_none_token_is_rejected(client, auth_headers):
    token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(_payload(sub='1'))}."
    assert decode_access_token(token) is None
    assert client.get(ME_URL, headers=_bearer(token)).status_code == 401


def test_token_with_different_hmac_algorithm_is_rejected(client, auth_headers):
    token = _encode(_payload(), algorithm="HS512")
    assert decode_access_token(token) is None
    assert client.get(ME_URL, headers=_bearer(token)).status_code == 401


def test_token_without_sub_is_rejected(client, auth_headers):
    payload = _payload()
    del payload["sub"]
    assert client.get(ME_URL, headers=_bearer(_encode(payload))).status_code == 401


@pytest.mark.parametrize("sub", ["abc", "1.5", ""])
def test_token_with_non_integer_sub_is_rejected(client, auth_headers, sub):
    assert client.get(ME_URL, headers=_bearer(_encode(_payload(sub=sub)))).status_code == 401


def test_token_for_unknown_household_is_rejected(client, auth_headers):
    assert client.get(ME_URL, headers=_bearer(create_access_token(subject=987654))).status_code == 401


# #56
@pytest.mark.parametrize("claim", ["exp", "sub"])
def test_decode_access_token_requires_exp_and_sub(claim):
    payload = _payload()
    del payload[claim]
    assert decode_access_token(_encode(payload)) is None


def test_token_without_exp_is_rejected(client, auth_headers):
    household_id = client.get(ME_URL, headers=auth_headers).json()["id"]
    token = _encode({"sub": str(household_id)})
    assert client.get(ME_URL, headers=_bearer(token)).status_code == 401


def test_missing_and_malformed_authorization_headers(client, auth_headers):
    token = auth_headers["Authorization"].split(" ", 1)[1]
    assert client.get(ME_URL).status_code == 401
    assert client.get(ME_URL, headers={"Authorization": "Bearer "}).status_code == 401
    assert client.get(ME_URL, headers={"Authorization": f"Basic {token}"}).status_code == 401
    assert client.get(ME_URL, headers={"Authorization": token}).status_code == 401


def test_unauthorized_responses_carry_www_authenticate_header(client):
    res = client.get(ME_URL, headers=_bearer("garbage"))
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "Bearer"


def test_token_of_deleted_household_stops_working(client, auth_headers, db_session):
    from app.models.household import Household

    household_id = client.get(ME_URL, headers=auth_headers).json()["id"]
    db_session.query(Household).filter(Household.id == household_id).delete()
    db_session.commit()
    assert client.get(ME_URL, headers=auth_headers).status_code == 401


# --- bcrypt cost (#61) ----------------------------------------------------------------------------------

def test_production_bcrypt_cost_is_12_outside_the_test_suite(tmp_path):
    """conftest lowers BCRYPT_ROUNDS for speed: prove a plain import (as in production) still hashes at 12,
    for real hashes and for the login timing-equalization dummy."""
    code = (
        "from app.core import security as s; "
        "print(s.PRODUCTION_BCRYPT_ROUNDS, s.BCRYPT_ROUNDS, s.hash_password('x')[:7], s._DUMMY_HASH[:7])"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("ENVIRONMENT", "SECRET_KEY")}
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'unused.db'}"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env).stdout.split()
    assert out == ["12", "12", "$2b$12$", "$2b$12$"]


def test_suite_hashes_at_reduced_cost_and_dummy_matches():
    from app.core import security

    assert security.BCRYPT_ROUNDS == 4
    assert security.hash_password("x").startswith("$2b$04$")
    assert security._DUMMY_HASH.startswith("$2b$04$")
