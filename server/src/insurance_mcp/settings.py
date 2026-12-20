"""The MCP server's settings, read from .env.

Only the server's own settings are declared here. The admin connection string
(ADMIN_DATABASE_URL) is in the same .env file, but it isn't declared, so the
server never loads it and nothing in the server can connect as admin.
"""

from typing import Annotated

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

MIN_TOKEN_LENGTH = 32

# The token in .env.example. It's in a public repository, so everyone knows it.
EXAMPLE_TOKEN = "local-only-token-replace-with-your-own"


class Settings(BaseSettings):
    # extra="ignore": the settings for Docker and the setup command are in .env too.
    # hide_input_in_errors: a settings error never prints the tokens or the password.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    reader_database_url: str

    # Who may call: named tokens, or people signed in with Cognito (guide 8).
    # Set one or the other, never both.
    #
    # NoDecode: these are plain comma-separated text in .env, not JSON.
    # "local:<token>,claude:<token>" becomes {"local": "<token>", "claude": "<token>"}
    mcp_tokens: Annotated[dict[str, str] | None, NoDecode] = None
    # For Cognito, both of these: the user pool, such as eu-north-1_H5lhA7Crw,
    # and this server's address, https://<function URL>/mcp, which every token
    # must be for.
    cognito_user_pool_id: str | None = None
    mcp_server_url: str | None = None
    # "localhost,127.0.0.1" becomes ["localhost", "127.0.0.1"]
    allowed_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]

    rate_limit_per_minute: int = 60
    db_pool_max_size: int = 5
    host: str = "127.0.0.1"
    port: int = 8000

    # AWS Lambda sets this itself. Don't put it in .env.
    aws_lambda_function_name: str | None = None

    @field_validator("mcp_tokens", mode="before")
    @classmethod
    def parse_tokens(cls, value: str | None) -> dict[str, str] | None:
        if value is None:
            return None  # Not set: the server uses Cognito instead.
        tokens = {}
        for pair in value.split(","):
            name, _, token = pair.strip().partition(":")
            if not name or not token:
                raise ValueError("MCP_TOKENS must be name:token pairs, separated by commas.")
            if name in tokens:
                raise ValueError(f"The token name {name!r} is used twice in MCP_TOKENS.")
            if len(token) < MIN_TOKEN_LENGTH:
                raise ValueError(
                    f"The token for {name!r} is shorter than {MIN_TOKEN_LENGTH} characters. "
                    "Make one with: uv run python -m insurance_mcp.auth"
                )
            tokens[name] = token
        return tokens

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def parse_hosts(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, list):
            return value
        return [host.strip() for host in value.split(",") if host.strip()]

    @field_validator("mcp_server_url")
    @classmethod
    def check_server_url(cls, value: str | None) -> str | None:
        """Tokens must name this address exactly, so a slip here refuses every sign-in."""
        if value is not None and not (value.startswith("https://") and value.endswith("/mcp")):
            raise ValueError("MCP_SERVER_URL must start with https:// and end with /mcp.")
        return value

    @model_validator(mode="after")
    def one_way_to_sign_in(self) -> Settings:
        """Tokens or Cognito, never both, so a forgotten token can't open a server
        that's meant to need a sign-in. And never half of Cognito's settings."""
        cognito = (self.cognito_user_pool_id, self.mcp_server_url)
        if self.mcp_tokens and any(cognito):
            raise ValueError(
                "Set MCP_TOKENS or the Cognito settings, not both. "
                "To sign in with Cognito, remove MCP_TOKENS."
            )
        if any(cognito) and not all(cognito):
            raise ValueError("Cognito needs both COGNITO_USER_POOL_ID and MCP_SERVER_URL.")
        if not self.mcp_tokens and not any(cognito):
            raise ValueError("Set MCP_TOKENS, or COGNITO_USER_POOL_ID and MCP_SERVER_URL.")
        return self

    @model_validator(mode="after")
    def refuse_the_example_token(self) -> Settings:
        """The example token is only safe while nothing but this machine can connect."""
        this_machine_only = self.host in ("127.0.0.1", "localhost", "::1")
        tokens = self.mcp_tokens or {}
        if EXAMPLE_TOKEN in tokens.values() and not this_machine_only:
            raise ValueError(
                "MCP_TOKENS has the example token, which is public. "
                "Make your own with: uv run python -m insurance_mcp.auth"
            )
        return self
