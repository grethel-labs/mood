import hashlib
import io
import json
import re
import tarfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from helpers import make
from mood import cli, wallpapers
from mood.palette import InvalidError, load_palette
from mood.wallpapers import Photos, check_selection, choose

OCEAN = b"\xff\xd8 not really a photo of the ocean \xff\xd9"
NIGHT = b"\xff\xd8 a night \xff\xd9"


def manifest() -> dict[str, Any]:
    real = wallpapers.load_manifest()
    photos = {
        mood: {
            **real["photos"][mood],
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
        for mood, data in (("ocean", OCEAN), ("night", NIGHT))
    }
    return {**real, "photos": photos}


@pytest.fixture
def photos(tmp_path: Path) -> Photos:
    return Photos(tmp_path / "photos", manifest())


def source_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "ocean.jpg").write_bytes(OCEAN)
    (folder / "night.jpg").write_bytes(b"tampered")
    (folder / "notes.txt").write_text("other content")
    return folder


def test_the_manifest_credits_every_mood_of_the_palette() -> None:
    found = wallpapers.load_manifest()
    assert list(found["photos"]) == list(load_palette()["moods"])
    assert found["licence"] == {"name": "Unsplash License", "url": "https://unsplash.com/license"}
    for mood, entry in found["photos"].items():
        assert entry["file"] == f"{mood}.jpg"
        assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        assert entry["source"] == f"https://unsplash.com/photos/{entry['unsplash_id']}"
        assert entry["photographer"]
        assert "&#" not in entry["photographer"]
    assert sum(e["bytes"] for e in found["photos"].values()) > 50_000_000


def test_install_from_a_folder_takes_only_checked_photos(photos: Photos, tmp_path: Path) -> None:
    report = photos.install(source_dir(tmp_path))
    assert report == {"installed": ["ocean"], "refused": ["night"], "missing": []}
    assert photos.available("ocean")
    assert not photos.available("night")
    assert sorted(p.name for p in photos.folder.iterdir()) == ["ocean.jpg"]


def test_install_from_a_tar_ignores_everything_else(photos: Photos, tmp_path: Path) -> None:
    archive = tmp_path / "mood-photos-1.tar"
    with tarfile.open(archive, "w") as tar:
        for name, data in (
            ("mood-photos-1/ocean.jpg", OCEAN),
            ("../night.jpg", NIGHT),
            ("evil.sh", b"x"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("night.jpg")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    report = photos.install(archive)
    assert report["installed"] == ["ocean"]
    assert "night" in report["missing"]
    assert not (tmp_path / "night.jpg").exists()
    assert not (photos.folder / "evil.sh").exists()


def test_a_photo_changed_on_disk_is_no_longer_served(photos: Photos, tmp_path: Path) -> None:
    photos.install(source_dir(tmp_path))
    assert photos.available("ocean")
    (photos.folder / "ocean.jpg").write_bytes(b"\xff\xd8 changed \xff\xd9 ....")
    assert not photos.available("ocean")


def test_choose(photos: Photos, tmp_path: Path) -> None:
    selection = check_selection(
        {"default": "generated", "overrides": {"ocean": "photo", "night": "photo"}}
    )
    assert choose(selection, "zen", photos) == {"source": "generated"}
    assert choose(selection, "custom", photos) == {"source": "generated"}
    assert choose(selection, "ocean", photos) == {
        "source": "generated",
        "reason": "the photo is not installed",
    }
    photos.install(source_dir(tmp_path))
    chosen = choose(selection, "ocean", photos)
    assert chosen["source"] == "photo"
    assert chosen["url"] == "/v1/photos/ocean.jpg"
    assert chosen["credit"]["photographer"] == "Daniel Lerman"
    assert chosen["credit"]["licence"] == "Unsplash License"
    everything = check_selection({"default": "photo", "overrides": {"ocean": "generated"}})
    assert choose(everything, "ocean", photos) == {"source": "generated"}


@pytest.mark.parametrize(
    "body",
    [
        {"default": "slideshow", "overrides": {}},
        {"default": "photo"},
        {"default": "photo", "overrides": {"nope": "photo"}},
        {"default": "photo", "overrides": {"custom": "photo"}},
        {"default": "photo", "overrides": {"ocean": "video"}},
        {"default": "photo", "overrides": [], "x": 1},
        [],
    ],
)
def test_bad_selections(body: Any) -> None:
    with pytest.raises(InvalidError):
        check_selection(body)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[tuple[TestClient, dict[str, str], Photos]]:
    photos = Photos(tmp_path / "data" / "photos", manifest())
    app, store = make(tmp_path / "data", photos=photos)
    write = {"authorization": "Bearer " + store.add_token("w", "write")}
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client, write, photos
    store.close()


def test_wallpaper_api(client: tuple[TestClient, dict[str, str], Photos], tmp_path: Path) -> None:
    http, write, photos = client
    assert http.get("/v1/wallpapers").status_code == 401
    listed = http.get("/v1/wallpapers", headers=write).json()
    assert (listed["default"], listed["overrides"]) == ("generated", {})
    assert listed["photos"]["ocean"] == {
        "installed": False,
        "photographer": "Daniel Lerman",
        "source": "https://unsplash.com/photos/GBkssTODNT0",
    }
    body = {"default": "generated", "overrides": {"ocean": "photo"}}
    assert http.put("/v1/wallpapers", headers=write, json={"default": "x"}).status_code == 400
    assert http.put("/v1/wallpapers", headers=write, json=body).json() == body
    http.put("/v1/scopes/home/mood", headers=write, json={"id": "ocean"})
    first = http.get("/v1/scopes/den/wallpaper", headers=write).json()
    assert (first["mood"], first["source"], first["revision"]) == ("ocean", "generated", 1)
    assert http.get("/v1/photos/ocean.jpg", headers=write).status_code == 404
    photos.install(source_dir(tmp_path))
    second = http.get("/v1/scopes/den/wallpaper", headers=write).json()
    assert second["source"] == "photo"
    image = http.get(second["url"], headers=write)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert image.content == OCEAN
    assert http.get("/v1/photos/ocean.jpg").status_code == 401
    assert http.get("/v1/photos/..%2Fmood.db", headers=write).status_code == 404
    assert http.get("/v1/photos/nope.jpg", headers=write).status_code == 404


def test_cli_photos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = {"MOOD_DATA_DIR": str(tmp_path / "data")}
    assert cli.main(["photos", "status"], env) == 0
    status = json.loads(capsys.readouterr().out)
    assert status == {"installed": 0, "of": 40}
    assert cli.main(["photos", "install", str(tmp_path / "nothing")], env) == 2
    folder = source_dir(tmp_path)
    capsys.readouterr()
    assert cli.main(["photos", "install", str(folder)], env) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["installed"] == []  # these are not the real photos
    assert report["refused"] == ["ocean", "night"]
