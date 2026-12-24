"""Command line setup, for recordings saved from Site Pitch Studio.

    python -m phonebot.enroll business.json recording.json --agreed-by "Marcus Reed"

The recording can be any audio file, or the JSON file the Studio stores ({"format": "wav", "base64": "..."}).
"""
import argparse
import base64
import json
import os
import tempfile
from pathlib import Path

from .store import Store
from .voice import pick_engine


def unpack(path: Path, out: Path) -> Path:
    if path.suffix != ".json":
        return path
    d = json.loads(path.read_text())
    if d.get("format") != "wav":
        raise SystemExit("Not a Studio voice recording.")
    out.write_bytes(base64.b64decode(d["base64"], validate=True))
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("business", type=Path)
    a.add_argument("recording", type=Path)
    a.add_argument("--agreed-by", required=True, help="name of the owner who agreed to the voice copy")
    args = a.parse_args()
    data = Path(os.getenv("PHONEBOT_DATA", "data"))
    with tempfile.TemporaryDirectory() as tmp:
        made = Store(data).setup(pick_engine(data), json.loads(args.business.read_text()),
                                 unpack(args.recording, Path(tmp, "sample.wav")), args.agreed_by)
    print(f"{made['business']['name']} is ready: {len(made['pack'])} lines in {args.agreed_by}'s voice.")
    if made["review"]:
        print("Listen to these before going live, they could not be confirmed: " + ", ".join(made["review"]))


if __name__ == "__main__":
    main()
