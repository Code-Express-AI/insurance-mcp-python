"""Who's calling: from a named bearer token, or from a Cognito sign-in.

The server uses one or the other, never both (settings.py):

- Named tokens (the default): each AI client sends its own token, and its
  name is the caller.
- Cognito: each person signs in, and their assistant sends an access token
  that Cognito signed. The server checks it, and never sees a password.

Either way, the result is a Caller. Its key is what row-level security uses:
it decides which states' customers the caller sees (sql/060_row_security.sql).

Run this file to print a new random token:  uv run python -m insurance_mcp.auth
"""

import hmac
import logging
import secrets
from dataclasses import dataclass

import jwt

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Caller:
    """Who made a request.

    name: readable, for the audit log and the server log: claude, or a username.
    key:  what row-level security and the rate limit use. With named tokens it's
          the same as the name. With Cognito it's the person's sub, a random id
          that never changes, even if the username does.
    """

    name: str
    key: str


def bearer_token(authorization: str | None) -> str | None:
    """The token in an "Authorization: Bearer <token>" header, or None."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def caller_for(authorization: str | None, tokens: dict[str, str]) -> Caller | None:
    """The caller named by a bearer token, or None.

    hmac.compare_digest takes the same time whether the first character or the
    last one is wrong, so response times don't leak how close a guess was.
    """
    token = bearer_token(authorization)
    if token is None:
        return None
    for name, expected in tokens.items():
        if hmac.compare_digest(token.encode(), expected.encode()):
            return Caller(name=name, key=name)
    return None


class CognitoCheck:
    """Checks the access tokens that an Amazon Cognito user pool signed.

    A token passes only if all of these hold:

        signature   made with one of the pool's published keys, RS256 only
        iss         this user pool
        aud         this server's URL, so a token for another app is refused
        exp         not in the past
        token_use   access, so an ID token is refused
        scope       includes mcp.read

    client_id isn't checked: with client ID metadata documents (CIMD) it's the
    address of the assistant's document, and the pool already decided which
    assistants it accepts.
    """

    def __init__(self, user_pool_id: str, server_url: str):
        # A pool id starts with its region: eu-north-1_H5lhA7Crw
        region = user_pool_id.split("_")[0]
        self.issuer = f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
        self.audience = server_url
        # Cognito writes a scope with the resource server's identifier in front.
        self.scope = f"{server_url}/mcp.read"
        # Fetches the pool's public keys the first time, then keeps them.
        self.keys = jwt.PyJWKClient(f"{self.issuer}/.well-known/jwks.json")

    def caller_for(self, authorization: str | None) -> Caller | None:
        """The person who signed in, or None. Why a token failed is never sent back."""
        token = bearer_token(authorization)
        if token is None:
            return None
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iss", "aud", "sub", "username"]},
            )
        except jwt.PyJWKClientConnectionError:
            logger.error("Could not fetch the user pool's keys from %s", self.issuer)
            return None
        except jwt.PyJWTError:
            return None
        if claims.get("token_use") != "access":
            return None
        if self.scope not in str(claims.get("scope", "")).split():
            return None
        return Caller(name=claims["username"], key=claims["sub"])


def new_token() -> str:
    """43 random characters (256 bits): letters, digits, - and _ only."""
    return secrets.token_urlsafe(32)


if __name__ == "__main__":
    print(new_token())
