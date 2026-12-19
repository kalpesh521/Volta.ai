"""Credential sealing: round trip, tamper detection, binding to the home, and the production key rule."""
from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from app.connectors.secrets import (
    CredentialsError,
    connector_key,
    decrypt_credentials,
    encrypt_credentials,
    generate_key,
)

KEY = base64.urlsafe_b64decode(generate_key())
CREDS = {"site_id": "123456", "api_key": "SECRET-KEY-VALUE"}


def test_round_trip_and_ciphertext_hides_the_secret():
    blob = encrypt_credentials(CREDS, household_id="home_a", key=KEY)
    assert "SECRET" not in blob and "123456" not in blob
    assert decrypt_credentials(blob, household_id="home_a", key=KEY) == CREDS
    assert encrypt_credentials(CREDS, household_id="home_a", key=KEY) != blob, "fresh nonce every time"


def test_tampered_blob_is_rejected():
    raw = bytearray(base64.b64decode(encrypt_credentials(CREDS, household_id="home_a", key=KEY)))
    raw[-1] ^= 0x01
    with pytest.raises(CredentialsError) as err:
        decrypt_credentials(base64.b64encode(bytes(raw)).decode(), household_id="home_a", key=KEY)
    assert "SECRET" not in str(err.value)


def test_blob_copied_to_another_home_or_opened_with_another_key_fails():
    blob = encrypt_credentials(CREDS, household_id="home_a", key=KEY)
    with pytest.raises(CredentialsError):
        decrypt_credentials(blob, household_id="home_b", key=KEY)
    with pytest.raises(CredentialsError):
        decrypt_credentials(blob, household_id="home_a", key=base64.urlsafe_b64decode(generate_key()))
    with pytest.raises(CredentialsError):
        decrypt_credentials("not base64!!", household_id="home_a", key=KEY)


def test_empty_blob_is_no_credentials():
    assert decrypt_credentials(None, household_id="h", key=KEY) == {}


def test_key_rules():
    good = generate_key()
    assert connector_key(SimpleNamespace(CONNECTOR_SECRET_KEY=good, ENVIRONMENT="production")) == base64.urlsafe_b64decode(good)
    with pytest.raises(RuntimeError):
        connector_key(SimpleNamespace(CONNECTOR_SECRET_KEY="", ENVIRONMENT="production", JWT_SECRET_KEY="x"))
    with pytest.raises(RuntimeError):
        connector_key(SimpleNamespace(CONNECTOR_SECRET_KEY="dG9vLXNob3J0", ENVIRONMENT="development"))
    dev = connector_key(SimpleNamespace(CONNECTOR_SECRET_KEY="", ENVIRONMENT="development", JWT_SECRET_KEY="x"))
    assert len(dev) == 32
    assert dev == connector_key(SimpleNamespace(CONNECTOR_SECRET_KEY="", ENVIRONMENT="development", JWT_SECRET_KEY="x"))
