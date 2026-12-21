"""The server's settings: tokens are checked at startup, and there's no admin connection."""

import pytest
from pydantic import ValidationError

from insurance_mcp.auth import new_token
from insurance_mcp.settings import EXAMPLE_TOKEN, Settings


def make_settings(**values) -> Settings:
    """Settings from these values only: _env_file=None, so your own .env is never read."""
    return Settings(_env_file=None, reader_database_url="postgresql://mcp_reader@x/db", **values)


def test_tokens_are_read_as_name_and_token_pairs():
    first, second = new_token(), new_token()
    settings = make_settings(mcp_tokens=f"claude:{first}, copilot:{second}")

    assert settings.mcp_tokens == {"claude": first, "copilot": second}


def test_the_server_refuses_to_start_with_a_token_under_32_characters():
    with pytest.raises(ValidationError, match="shorter than 32 characters"):
        make_settings(mcp_tokens="claude:too-short")


@pytest.mark.parametrize("tokens", ["no-colon-at-all", ":no-name", "no-token:"])
def test_the_server_refuses_to_start_with_a_malformed_token_setting(tokens):
    with pytest.raises(ValidationError, match="name:token pairs"):
        make_settings(mcp_tokens=tokens)


def test_the_server_refuses_to_start_with_a_token_name_used_twice():
    with pytest.raises(ValidationError, match="used twice"):
        make_settings(mcp_tokens=f"claude:{new_token()},claude:{new_token()}")


def test_the_server_refuses_the_example_token_when_other_machines_can_connect():
    with pytest.raises(ValidationError, match="example token"):
        make_settings(mcp_tokens=f"local:{EXAMPLE_TOKEN}", host="0.0.0.0")


def test_a_settings_error_never_shows_the_tokens_or_the_connection_string():
    with pytest.raises(ValidationError) as error:
        make_settings(mcp_tokens=f"local:{EXAMPLE_TOKEN}", host="0.0.0.0")
    with pytest.raises(ValidationError) as short_token_error:
        make_settings(mcp_tokens="claude:too-short")

    assert EXAMPLE_TOKEN not in str(error.value)
    assert "postgresql://" not in str(error.value)
    assert "too-short" not in str(short_token_error.value)


POOL = "eu-north-1_AbCdEfGhI"
SERVER_URL = "https://abc123.lambda-url.eu-north-1.on.aws/mcp"


def test_the_server_accepts_cognito_settings_without_tokens():
    settings = make_settings(cognito_user_pool_id=POOL, mcp_server_url=SERVER_URL)

    assert settings.mcp_tokens is None


def test_the_server_refuses_to_start_with_both_tokens_and_cognito():
    # A token left over from testing must not open a server that needs a sign-in.
    with pytest.raises(ValidationError, match="not both"):
        make_settings(
            mcp_tokens=f"claude:{new_token()}", cognito_user_pool_id=POOL, mcp_server_url=SERVER_URL
        )


@pytest.mark.parametrize(
    "cognito", [{"cognito_user_pool_id": POOL}, {"mcp_server_url": SERVER_URL}]
)
def test_the_server_refuses_to_start_with_half_of_the_cognito_settings(cognito):
    with pytest.raises(ValidationError, match="needs both"):
        make_settings(**cognito)


def test_the_server_refuses_to_start_with_no_way_to_sign_in():
    with pytest.raises(ValidationError, match="Set MCP_TOKENS, or"):
        make_settings()


@pytest.mark.parametrize(
    "url",
    [
        "http://abc123.lambda-url.eu-north-1.on.aws/mcp",
        "https://abc123.lambda-url.eu-north-1.on.aws/mcp/",
        "https://abc123.lambda-url.eu-north-1.on.aws",
    ],
    ids=["http", "trailing-slash", "no-mcp"],
)
def test_the_server_refuses_a_server_url_that_no_token_could_match(url):
    with pytest.raises(ValidationError, match="must start with https:// and end with /mcp"):
        make_settings(cognito_user_pool_id=POOL, mcp_server_url=url)


def test_allowed_hosts_are_read_as_a_list():
    settings = make_settings(mcp_tokens=f"a:{new_token()}", allowed_hosts="localhost, 127.0.0.1")

    assert settings.allowed_hosts == ["localhost", "127.0.0.1"]


def test_the_server_settings_have_no_admin_connection_string():
    assert not any("admin" in name for name in Settings.model_fields)


def test_a_new_token_is_long_enough():
    assert len(new_token()) >= 32
