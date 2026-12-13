"""Make the photo archive `mood-photos-1.tar` from a folder of the owner's mood photos.

    uv run python scripts/pack_photos.py FOLDER OUT.tar

Every photo must have the SHA-256 that `src/mood/data/photos.json` names; anything else
in the folder is left out. The archive is reproducible (sorted, owner 0, time 0) and
carries `CREDITS.md`, written from the manifest. JPEGs do not compress, so it is a plain
tar. Install it with `mood photos install OUT.tar`.
"""

from __future__ import annotations

import hashlib
import io
import sys
import tarfile
from pathlib import Path

from mood.wallpapers import load_manifest

TOP = "mood-photos-1"


def credits_text(manifest: dict[str, object]) -> str:
    photos = manifest["photos"]
    assert isinstance(photos, dict)
    licence = manifest["licence"]
    assert isinstance(licence, dict)
    lines = [
        "# Mood photos",
        "",
        f"Each file is a derivative of a free photo on Unsplash: {manifest['derivative']}.",
        f"They are used under the [{licence['name']}]({licence['url']}), which does not ask",
        "for attribution; the photographers are named here as a courtesy.",
        "",
        "| Mood | Photo | Photographer | SHA-256 |",
        "| --- | --- | --- | --- |",
    ]
    for mood, entry in photos.items():
        lines.append(
            f"| `{mood}` | [{entry['unsplash_id']}]({entry['source']}) | "
            f"{entry['photographer']} | `{entry['sha256']}` |"
        )
    return "\n".join(lines) + "\n"


def add(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(f"{TOP}/{name}")
    info.size, info.mode, info.mtime = len(data), 0o644, 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    tar.addfile(info, io.BytesIO(data))


def main(folder: Path, out: Path) -> int:
    manifest = load_manifest()
    wrong = []
    with tarfile.open(out, "w", format=tarfile.PAX_FORMAT) as tar:
        add(tar, "CREDITS.md", credits_text(manifest).encode())
        for mood, entry in sorted(manifest["photos"].items()):
            data = (folder / entry["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                wrong.append(mood)
                continue
            add(tar, entry["file"], data)
    if wrong:
        out.unlink()
        print("not the photos of the manifest: " + ", ".join(wrong), file=sys.stderr)
        return 1
    print(hashlib.sha256(out.read_bytes()).hexdigest() + "  " + out.name)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
