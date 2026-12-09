"""Build the N2 VOICEVOX manifest and write the N2 playback index."""

import argparse
from pathlib import Path

from prepare_jlpt_n2 import EDITORIAL, OUTPUT, ROOT
from prepare_n3_audio import build, playback

AUDIO = OUTPUT / "audio"
INDEX = ROOT / "frontend/public/assets/japanese-audio-n2-index.json"
SPOKEN = {
    "気を付ける": "きをつける",
    "片付く": "かたずく",
    "言付ける": "ことずける",
    "近付ける": "ちかずける",
    "縮む": "ちじむ",
    "縮める": "ちじめる",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--export-index", action="store_true")
    args = parser.parse_args()
    if args.mapping:
        playback(args.mapping, args.export_index, AUDIO, INDEX)
    else:
        build(OUTPUT, EDITORIAL, 2, SPOKEN)


if __name__ == "__main__":
    main()
