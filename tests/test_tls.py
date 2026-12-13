import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from cryptography import x509

from helpers import make, running
from mood import tls

NOW = datetime(2026, 12, 13, tzinfo=UTC)


def names(path: Path) -> list[str]:
    certificate = x509.load_pem_x509_certificate(path.read_bytes())
    found = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return [str(n.value) for n in found]


def test_authority_and_certificate_are_made_once(tmp_path: Path) -> None:
    files = tls.Files(tmp_path / "tls")
    wanted = tls.names_for(["mood.example.test"])
    assert tls.ensure(files, wanted, NOW) == ["authority", "certificate"]
    assert tls.ensure(files, wanted, NOW) == []
    assert names(files.cert)[:2] == ["mood.example.test", "localhost"]
    assert files.ca_key.stat().st_mode & 0o777 == 0o600


def test_a_new_name_or_the_end_gives_a_new_certificate(tmp_path: Path) -> None:
    files = tls.Files(tmp_path / "tls")
    tls.ensure(files, tls.names_for([]), NOW)
    assert tls.ensure(files, tls.names_for(["192.0.2.7"]), NOW) == ["certificate"]
    later = NOW + timedelta(days=tls.SERVER_DAYS - tls.RENEW_BEFORE_DAYS + 1)
    assert tls.ensure(files, tls.names_for(["192.0.2.7"]), later) == ["certificate"]


@pytest.mark.parametrize("name", ["bad name", "-x", "a" * 300])
def test_bad_names(name: str) -> None:
    with pytest.raises(tls.TlsError):
        tls.check_name(name)


def test_https_with_the_authority_and_without(tmp_path: Path) -> None:
    files = tls.Files(tmp_path / "tls")
    tls.ensure(files, tls.names_for([]), datetime.now(UTC))
    app, store = make(tmp_path / "data")
    with running(app, ssl_certfile=str(files.cert), ssl_keyfile=str(files.key)) as found:
        base = found.replace("127.0.0.1", "localhost")
        trusted = ssl.create_default_context(cafile=str(files.ca))
        assert httpx.get(base + "/healthz", verify=trusted).status_code == 200
        with pytest.raises(httpx.ConnectError):
            httpx.get(base + "/healthz")  # the system's authorities do not know it
    store.close()
