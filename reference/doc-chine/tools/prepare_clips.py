#!/usr/bin/env python3
"""Prépare les extraits vidéo en JPEG 12 fps pour VideoPlate.

Usage : python3 tools/prepare_clips.py [whitehouse hearing ...]
Lit assets/video/<name>.mp4 et écrit build/vidcache/<name>/f%05d.jpg + meta.json.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VID = ROOT / "assets" / "video"
CACHE = ROOT / "build" / "vidcache"


def main(names):
    for name in names:
        src = next(iter(VID.glob(name + ".*")), None)
        if src is None:
            print(f"{name}: source absente")
            continue
        d = CACHE / name
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("f*.jpg"):
            old.unlink()
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(src),
             "-vf", "fps=12,scale=-2:540", "-q:v", "3", str(d / "f%05d.jpg")],
            check=True,
        )
        n = len(list(d.glob("f*.jpg")))
        meta = {"name": name, "src": str(src), "fps": 12, "w": 960, "h": 540, "n": n}
        (d / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        print(f"{name}: {n} frames -> {d}")


if __name__ == "__main__":
    names = sys.argv[1:]
    if not names:
        sys.exit("usage : python3 tools/prepare_clips.py <nom_clip> [<nom_clip> ...]\n"
                 "les sources sont lues dans assets/video/<nom>.*")
    main(names)
