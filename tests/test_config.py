import ipaddress
from pathlib import Path

import pytest

from mood.config import Config, ConfigError

SIGN_IN = {
    "MOOD_OIDC_ISSUER": "https://auth.example.test/application/o/mood/",
    "MOOD_OIDC_CLIENT_ID": "id",
    "MOOD_OIDC_CLIENT_SECRET": "a-secret-value",
    "MOOD_PUBLIC_URL": "https://mood.example.test:8446/",
}


def test_defaults() -> None:
    config = Config.from_env({})
    assert config.port == 8446
    assert config.host == "127.0.0.1"
    assert config.time_zone == "UTC"
    assert config.editors_group == "mood-editors"
    assert config.session_hours == 8
    assert config.oidc is None
    assert config.read_networks == ()
    assert config.database == Path("/data/mood.db")


def test_everything() -> None:
    config = Config.from_env(
        {
            **SIGN_IN,
            "MOOD_DATA_DIR": "/srv/mood",
            "MOOD_PORT": "9000",
            "MOOD_TIME_ZONE": "Europe/Berlin",
            "MOOD_READ_NETWORKS": "192.168.1.0/24, fd00::/8",
            "MOOD_EDITORS_GROUP": "family-mood",
            "MOOD_SESSION_HOURS": "1.5",
            "MOOD_OIDC_CA_FILE": "/run/ca.pem",
            "MOOD_TLS_AUTO": "true",
            "MOOD_TLS_NAMES": "mood.example.test, 192.0.2.10",
        }
    )
    assert config.public_url == "https://mood.example.test:8446"
    assert config.origin == "https://mood.example.test:8446"
    assert config.oidc is not None
    assert config.oidc.issuer == "https://auth.example.test/application/o/mood"
    assert config.oidc.ca_file == Path("/run/ca.pem")
    assert config.read_networks[0] == ipaddress.ip_network("192.168.1.0/24")
    assert config.editors_group == "family-mood"
    assert config.tls_auto is True
    assert config.tls_names == ("mood.example.test", "192.0.2.10")
    assert config.zone.key == "Europe/Berlin"


def test_secrets_stay_out_of_repr() -> None:
    config = Config.from_env({**SIGN_IN, "MOOD_OPSTEND_TOKEN": "t" * 30})
    assert "a-secret-value" not in repr(config)
    assert "t" * 30 not in repr(config)


@pytest.mark.parametrize(
    "env",
    [
        {"MOOD_PORT": "x"},
        {"MOOD_PORT": "70000"},
        {"MOOD_TIME_ZONE": "Mars/Base"},
        {"MOOD_SESSION_HOURS": "0"},
        {"MOOD_SESSION_HOURS": "x"},
        {"MOOD_READ_NETWORKS": "home"},
        {"MOOD_PUBLIC_URL": "http://mood.example.test"},
        {"MOOD_PUBLIC_URL": "https://user:pw@mood.example.test"},
        {"MOOD_OIDC_ISSUER": "https://auth.example.test"},
        {**SIGN_IN, "MOOD_OIDC_ISSUER": "http://auth.example.test"},
        {**SIGN_IN, "MOOD_OIDC_SCOPES": "profile"},
        {"MOOD_TLS_CERT_FILE": "/a.pem"},
        {"MOOD_TLS_AUTO": "maybe"},
        {**SIGN_IN, "MOOD_OIDC_CA_PEM": "not a certificate"},
        {**SIGN_IN, "MOOD_OIDC_CA_PEM": "-----BEGIN CERTIFICATE-----", "MOOD_OIDC_CA_FILE": "/x"},
    ],
)
def test_bad_settings(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        Config.from_env(env)


def test_an_error_never_shows_a_secret() -> None:
    with pytest.raises(ConfigError) as caught:
        Config.from_env(
            {**SIGN_IN, "MOOD_OIDC_ISSUER": "http://x", "MOOD_OIDC_CLIENT_SECRET": "s3cr3t"}
        )
    assert "s3cr3t" not in str(caught.value)
