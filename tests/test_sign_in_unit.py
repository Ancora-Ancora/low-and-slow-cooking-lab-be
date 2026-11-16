import time

import pytest
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from low_and_slow_be.accounts.oidc import OidcClient
from low_and_slow_be.accounts.service import (
    SignInFailed,
    display_name_from,
    normalise_language,
    normalise_return_to,
)
from low_and_slow_be.core.config import Settings


@pytest.mark.parametrize("value", ["/status", "/a?b=c"])
def test_return_path_on_this_origin_is_kept(value: str):
    assert normalise_return_to(value) == value


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "https://evil.example/",
        "//evil.example",
        "/\\evil.example",
        "/a\tb",
        "/a\nb",
        "/" + "a" * 2048,
    ],
)
def test_return_path_leaving_the_origin_becomes_root(value: str | None):
    assert normalise_return_to(value) == "/"


def test_return_path_of_exactly_2048_characters_is_kept():
    value = "/" + "a" * 2047
    assert normalise_return_to(value) == value


@pytest.mark.parametrize("value", ["it", "en"])
def test_supported_language_is_kept(value: str):
    assert normalise_language(value) == value


@pytest.mark.parametrize("value", ["de", "IT", None])
def test_other_language_is_ignored(value: str | None):
    assert normalise_language(value) is None


def test_display_name_prefers_the_name():
    assert display_name_from({"sub": "s", "name": "Matteo", "email": "e"}) == "Matteo"


def test_display_name_falls_back_to_the_email():
    assert display_name_from({"sub": "s", "email": "e"}) == "e"


def test_display_name_falls_back_to_the_subject():
    assert display_name_from({"sub": "s"}) == "s"


# ID-token validation, against a key set held in memory (no provider, no network).

ISSUER = "https://issuer.test"
CLIENT_ID = "low-and-slow-dev"


def _oidc_client(keys: list[RSAKey]) -> OidcClient:
    client = OidcClient(Settings(oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID))
    client._metadata = {"issuer": ISSUER, "jwks_uri": "https://issuer.test/jwks"}
    client._jwks = KeySet(keys)
    return client


def _id_token(key: RSAKey, **overrides) -> str:
    claims = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "matteo",
        "exp": int(time.time()) + 300,
        "nonce": "the-nonce",
    } | overrides
    return jwt.encode({"alg": "RS256", "kid": key.kid}, claims, key)


@pytest.fixture
def key() -> RSAKey:
    return RSAKey.generate_key(2048, parameters={"kid": "k1"}, private=True)


def test_valid_id_token_gives_its_claims(key: RSAKey):
    claims = _oidc_client([key])._validate_id_token(_id_token(key), "the-nonce")
    assert claims["sub"] == "matteo"


@pytest.mark.parametrize(
    "overrides",
    [
        {"nonce": "another-nonce"},
        {"iss": "https://other.test"},
        {"aud": "another-client"},
        {"exp": int(time.time()) - 120},
        {"sub": ""},
        {"aud": [CLIENT_ID, "another-client"], "azp": "another-client"},
    ],
)
def test_id_token_with_a_wrong_claim_is_rejected(key: RSAKey, overrides: dict):
    with pytest.raises(SignInFailed):
        _oidc_client([key])._validate_id_token(_id_token(key, **overrides), "the-nonce")


@pytest.mark.parametrize("claim", ["nonce", "aud", "exp", "iss", "sub"])
def test_id_token_without_a_required_claim_is_rejected(key: RSAKey, claim: str):
    token = _id_token(key, **{claim: None})
    with pytest.raises(SignInFailed):
        _oidc_client([key])._validate_id_token(token, "the-nonce")


def test_id_token_signed_by_another_key_is_rejected(key: RSAKey):
    forger = RSAKey.generate_key(2048, parameters={"kid": "k1"}, private=True)
    with pytest.raises(SignInFailed):
        _oidc_client([key])._validate_id_token(_id_token(forger), "the-nonce")


def test_unknown_kid_reloads_the_jwks_once(key: RSAKey, monkeypatch: pytest.MonkeyPatch):
    rotated = RSAKey.generate_key(2048, parameters={"kid": "k2"}, private=True)
    client = _oidc_client([key])
    fetches: list[str] = []

    def fake_get_json(url: str) -> dict:
        fetches.append(url)
        return KeySet([rotated]).as_dict(private=False)

    monkeypatch.setattr(OidcClient, "_get_json", staticmethod(fake_get_json))

    assert client._validate_id_token(_id_token(rotated), "the-nonce")["sub"] == "matteo"
    assert fetches == ["https://issuer.test/jwks"]
