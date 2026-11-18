#!/usr/bin/env python3
"""Generate tiny, original-tone, DRM-free M4B and multi-MP3 audiobook fixtures.

Only writes inside a new, explicitly chosen *nonexistent* temporary directory.
Never download media or touch HAOS persistent media storage.
"""
import argparse
import json
from pathlib import Path
import subprocess


def generate(output: Path):
    if not output.is_absolute() or output.exists() or output.is_symlink():
        raise ValueError("Output must be an absolute, unused directory")
    if output == Path("/") or any(parent.is_symlink() for parent in output.parents):
        raise ValueError("Refusing unsafe output directory")
    output.mkdir(parents=True)
    books = output / "audiobooks"
    chapters = books / "Synthetic Story" / "Synthetic Story.m4b"
    chapters.parent.mkdir(parents=True)
    tags = output / "chapters.ffmetadata"
    tags.write_text(''';FFMETADATA1
 title=Synthetic Story
 artist=Test Author
 album=Synthetic Story
 comment=Generated tones - no copyrighted recording
 [CHAPTER]
 TIMEBASE=1/1000
 START=0
 END=3000
 title=Opening
 [CHAPTER]
 TIMEBASE=1/1000
 START=3000
 END=6000
 title=Middle
 [CHAPTER]
 TIMEBASE=1/1000
 START=6000
 END=9000
 title=Finale
'''.replace("\n ", "\n"), encoding="utf-8")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=370:duration=9:sample_rate=22050",
                    "-f", "ffmetadata", "-i", str(tags), "-map", "0:a", "-map_metadata", "1",
                    "-map_chapters", "1", "-c:a", "aac", "-b:a", "32k", str(chapters)], check=True)
    multi = books / "Test Author" / "Three-Part Sample"
    multi.mkdir(parents=True)
    for index, title in enumerate(("Beginning", "Journey", "Ending"), 1):
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                        "-f", "lavfi", "-i", f"sine=frequency={340+index*50}:duration=3:sample_rate=22050",
                        "-c:a", "libmp3lame", "-b:a", "48k", "-id3v2_version", "3",
                        "-metadata", f"title={title}", "-metadata", "album=Three-Part Sample",
                        "-metadata", "artist=Test Author", "-metadata", f"track={index}/3",
                        str(multi / f"{index:02} - {title}.mp3")], check=True)
    metadata = subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters", "-show_format",
                                        "-of", "json", str(chapters)], text=True)
    probe = json.loads(metadata)
    names = [x.get("tags", {}).get("title") for x in probe.get("chapters", [])]
    if names != ["Opening", "Middle", "Finale"]:
        raise RuntimeError(f"M4B chapters wrong: {names}")
    return books


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, help="Absolute path of new temporary directory")
    args = parser.parse_args()
    print(generate(args.output))
