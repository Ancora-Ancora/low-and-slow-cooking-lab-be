"""The OpenID Connect provider client: discovery, authorization URL, code redemption.

The ID token is validated with joserfc, the JOSE library of the Authlib project (Authlib
1.9 deprecates `authlib.jose` in its favour). Provider tokens never leave `redeem`.
"""

import threading
from typing import Annotated, Any

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.httpx_client import OAuth2Client
from fastapi import Depends
from joserfc import jwt
from joserfc.errors import InvalidKeyIdError, JoseError
from joserfc.jwk import KeySet

from low_and_slow_be.accounts.schemas import Language
from low_and_slow_be.accounts.service import SignInFailed
from low_and_slow_be.core.config import Settings, get_settings

SCOPE = "openid profile email"
ID_TOKEN_ALGORITHMS = ("RS256", "ES256")
HTTP_TIMEOUT = 10.0


class OidcClient:
    def __init__(self, settings: Settings) -> None:
        self.issuer = settings.oidc_issuer
        self._client_id = settings.oidc_client_id
        self._client_secret = settings.oidc_client_secret
        self._redirect_uri = settings.redirect_uri
        self._metadata: dict[str, Any] | None = None
        self._jwks: KeySet | None = None

    def authorization_url(
        self, *, state: str, nonce: str, code_verifier: str, language: Language | None
    ) -> str:
        extra = {"ui_locales": language} if language else {}
        with self._oauth_client() as client:
            url, _ = client.create_authorization_url(
                self._endpoint("authorization_endpoint"),
                state=state,
                code_verifier=code_verifier,
                nonce=nonce,
                **extra,
            )
        return url

    def redeem(self, *, code: str, code_verifier: str, nonce: str) -> dict[str, Any]:
        """Exchange the code for tokens and return the validated ID-token claims."""
        try:
            with self._oauth_client() as client:
                token = client.fetch_token(
                    self._endpoint("token_endpoint"),
                    grant_type="authorization_code",
                    code=code,
                    code_verifier=code_verifier,
                )
        except (AuthlibBaseError, httpx2.HTTPError, ValueError) as exc:
            raise SignInFailed(f"token request failed: {type(exc).__name__}") from exc
        id_token = token.get("id_token")
        if not isinstance(id_token, str):
            raise SignInFailed("token response has no ID token")
        return self._validate_id_token(id_token, nonce)

    def end_session_endpoint(self) -> str | None:
        value = self._discovery().get("end_session_endpoint")
        return value if isinstance(value, str) else None

    def _oauth_client(self) -> OAuth2Client:
        # A fresh client per call: OAuth2Client keeps the fetched token on itself, and the
        # instance of this class is shared by concurrent requests.
        return OAuth2Client(
            client_id=self._client_id,
            client_secret=self._client_secret,
            token_endpoint_auth_method="client_secret_basic",
            scope=SCOPE,
            redirect_uri=self._redirect_uri,
            code_challenge_method="S256",
            timeout=HTTP_TIMEOUT,
        )

    def _validate_id_token(self, id_token: str, nonce: str) -> dict[str, Any]:
        try:
            try:
                decoded = jwt.decode(id_token, self._keys(), algorithms=ID_TOKEN_ALGORITHMS)
            except InvalidKeyIdError:
                # The provider may have rotated its keys: reload the JWKS once.
                decoded = jwt.decode(
                    id_token, self._keys(reload=True), algorithms=ID_TOKEN_ALGORITHMS
                )
            claims = decoded.claims
            jwt.JWTClaimsRegistry(
                leeway=60,
                iss={"essential": True, "value": self.issuer},
                aud={"essential": True, "value": self._client_id},
                exp={"essential": True},
                sub={"essential": True},
                nonce={"essential": True, "value": nonce},
            ).validate(claims)
        except (JoseError, ValueError) as exc:
            raise SignInFailed(f"invalid ID token: {type(exc).__name__}") from exc
        # OIDC Core 3.1.3.7: with several audiences, the token must have been issued to us.
        if isinstance(claims.get("aud"), list) and claims.get("azp", self._client_id) != (
            self._client_id
        ):
            raise SignInFailed("invalid ID token: azp")
        return claims

    def _endpoint(self, name: str) -> str:
        value = self._discovery().get(name)
        if not isinstance(value, str):
            raise SignInFailed(f"provider metadata has no {name}")
        return value

    def _discovery(self) -> dict[str, Any]:
        if self._metadata is None:
            metadata = self._get_json(f"{self.issuer}/.well-known/openid-configuration")
            # OIDC Discovery 4.3: the metadata must name exactly the configured issuer.
            if metadata.get("issuer") != self.issuer:
                raise SignInFailed("provider metadata names another issuer")
            self._metadata = metadata
        return self._metadata

    def _keys(self, *, reload: bool = False) -> KeySet:
        if self._jwks is None or reload:
            try:
                self._jwks = KeySet.import_key_set(self._get_json(self._endpoint("jwks_uri")))
            except (JoseError, ValueError, TypeError) as exc:
                raise SignInFailed("provider JWKS is invalid") from exc
        return self._jwks

    @staticmethod
    def _get_json(url: str) -> dict[str, Any]:
        try:
            response = httpx2.get(url, timeout=HTTP_TIMEOUT)
            response.raise_for_status()
            body = response.json()
        except (httpx2.HTTPError, ValueError) as exc:
            raise SignInFailed(f"provider request failed: {type(exc).__name__}") from exc
        if not isinstance(body, dict):
            raise SignInFailed("provider answered with no JSON object")
        return body


_clients: dict[tuple[str, str, str, str], OidcClient] = {}
_clients_lock = threading.Lock()


def get_oidc_client(settings: Annotated[Settings, Depends(get_settings)]) -> OidcClient:
    """FastAPI dependency: one cached client (with its discovery and JWKS) per issuer."""
    key = (
        settings.oidc_issuer,
        settings.oidc_client_id,
        settings.oidc_client_secret,
        settings.redirect_uri,
    )
    with _clients_lock:
        client = _clients.get(key)
        if client is None:
            client = _clients[key] = OidcClient(settings)
        return client
