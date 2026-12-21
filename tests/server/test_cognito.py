"""Signing in with Cognito: which access tokens the server accepts, and the sign-in page.

The tests can't use a real user pool, so they make their own key pair and sign
tokens with it, the way Cognito does. The server is given the public half in
place of the pool's published keys. Everything else is the real check.
"""

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from insurance_mcp import auth
from insurance_mcp.auth import Caller, CognitoCheck
from insurance_mcp.settings import Settings

from .conftest import LIST_TOOLS, connect, serve

pytestmark = pytest.mark.anyio

POOL = "eu-north-1_AbCdEfGhI"
ISSUER = f"https://cognito-idp.eu-north-1.amazonaws.com/{POOL}"
SERVER_URL = "https://abc123.lambda-url.eu-north-1.on.aws/mcp"
SCOPE = f"{SERVER_URL}/mcp.read"
SUB = "a1b2c3d4-5678-90ab-cdef-1234567890ab"

POOL_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SOMEONE_ELSES_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class PoolKeys:
    """Stands in for PyJWKClient, which would fetch the pool's public keys."""

    def __init__(self, url: str):
        assert url == f"{ISSUER}/.well-known/jwks.json"

    def get_signing_key_from_jwt(self, token: str):
        public_key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(POOL_KEY.public_key()))
        return jwt.PyJWK.from_dict({**public_key, "alg": "RS256"})


@pytest.fixture(autouse=True)
def pool_keys(monkeypatch):
    monkeypatch.setattr(auth.jwt, "PyJWKClient", PoolKeys)


def access_token(key=POOL_KEY, algorithm="RS256", **changes) -> str:
    """An access token like the one Cognito gives an assistant, with any claim changed.

    A claim set to None is left out.
    """
    claims = {
        "iss": ISSUER,
        "aud": SERVER_URL,
        "sub": SUB,
        "username": "paddy-paws",
        "token_use": "access",
        "scope": SCOPE,
        "client_id": "https://claude.ai/oauth/claude-code-client-metadata",
        "exp": int(time.time()) + 3600,
    }
    claims.update(changes)
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm=algorithm)


def check(token: str) -> Caller | None:
    return CognitoCheck(POOL, SERVER_URL).caller_for(f"Bearer {token}")


# The token check ---------------------------------------------------------------------


def test_a_valid_access_token_names_the_person_and_keys_them_by_sub():
    assert check(access_token()) == Caller(name="paddy-paws", key=SUB)


@pytest.mark.parametrize(
    "token",
    [
        access_token(key=SOMEONE_ELSES_KEY),
        access_token(iss="https://cognito-idp.eu-north-1.amazonaws.com/eu-north-1_Other"),
        access_token(aud="https://some-other-app.example.com/api"),
        access_token(aud=None),
        access_token(exp=int(time.time()) - 60),
        access_token(token_use="id"),
        access_token(scope=f"{SERVER_URL}/mcp.write"),
        access_token(scope="mcp.read"),
        access_token(scope=None),
        access_token(sub=None),
        access_token(username=None),
    ],
    ids=[
        "signed-by-someone-else",
        "another-pool",
        "for-another-app",
        "no-audience",
        "expired",
        "id-token",
        "another-scope",
        "scope-without-the-server",
        "no-scope",
        "no-sub",
        "no-username",
    ],
)
def test_a_token_that_fails_any_check_is_refused(token):
    assert check(token) is None


def test_a_token_signed_with_a_shared_secret_is_refused():
    # The old trick: sign with HS256, using the public key as the "secret".
    # Only RS256 is accepted, so it fails before the key is even used.
    token = access_token(key="any-shared-secret-of-32-bytes-or-more", algorithm="HS256")

    assert check(token) is None


@pytest.mark.parametrize("authorization", [None, "", "Bearer", f"Token {access_token()}"])
def test_a_missing_or_malformed_header_is_refused(authorization):
    assert CognitoCheck(POOL, SERVER_URL).caller_for(authorization) is None


def test_garbage_is_refused_without_an_error():
    assert check("not.a.jwt") is None


# The server, set up for Cognito --------------------------------------------------------


@pytest.fixture
def cognito_settings(reader_url) -> Settings:
    return Settings(
        _env_file=None,
        reader_database_url=reader_url,
        cognito_user_pool_id=POOL,
        mcp_server_url=SERVER_URL,
    )


async def test_a_401_says_where_to_sign_in(cognito_settings):
    async with serve(cognito_settings, token=None) as http:
        response = await http.post("/mcp", json=LIST_TOOLS)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == (
        'Bearer resource_metadata="https://abc123.lambda-url.eu-north-1.on.aws'
        '/.well-known/oauth-protected-resource/mcp"'
    )


@pytest.mark.parametrize(
    "path",
    ["/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"],
)
async def test_the_sign_in_page_needs_no_token_and_names_the_pool_and_scope(cognito_settings, path):
    async with serve(cognito_settings, token=None) as http:
        response = await http.get(path)

    assert response.status_code == 200
    page = response.json()
    assert page["resource"] == SERVER_URL
    assert page["authorization_servers"] == [ISSUER]
    assert page["scopes_supported"] == [SCOPE]


async def test_with_named_tokens_there_is_no_sign_in_page(settings):
    async with serve(settings, token=None) as http:
        response = await http.get("/.well-known/oauth-protected-resource/mcp")

    assert response.status_code == 401


async def test_a_named_token_is_refused_when_the_server_uses_cognito(cognito_settings):
    async with serve(cognito_settings, token="local-test-token-0123456789abcdefghijklm") as http:
        response = await http.post("/mcp", json=LIST_TOOLS)

    assert response.status_code == 401


async def test_the_audit_log_shows_the_username_and_the_sub(cognito_settings, admin):
    async with connect(cognito_settings, token=access_token()) as client:
        result = await client.call_tool("get_dataset_info", {})

    assert not result.is_error
    row = admin.execute(
        "select caller, caller_key from insurance.audit_log order by id desc limit 1"
    ).fetchone()
    assert row == ("paddy-paws", SUB)
