#!/usr/bin/env python3
"""Generate a tiny *original*, uncompressed test-only AVI using the stdlib.

No network, ffmpeg, external video samples or codec dependencies are needed.
Jellyfin's real library/indexer and user-data endpoints exercise this movie.
"""
from pathlib import Path
import struct
import sys


def chunk(tag, content):
    assert len(tag) == 4
    return tag + struct.pack('<I', len(content)) + content + (b'\0' if len(content) % 2 else b'')


def avi_fixture():
    width = height = 64
    frame_count = 2
    frame_size = width * height * 3  # 24-bit RGB, naturally 4-byte aligned.
    frames = [b'\0' * frame_size] * frame_count
    main_header = struct.pack(
        '<14I', 1_000_000, frame_size, 0, 0x10, frame_count, 0, 1,
        frame_size, width, height, 0, 0, 0, 0,
    )
    stream_header = struct.pack(
        '<4s4sIHHIIIIIIIIhhhh',
        b'vids', b'DIB ', 0, 0, 0, 0, 1, 1, 0, frame_count,
        frame_size, 0xffffffff, 0, 0, 0, width, height,
    )
    # BITMAPINFOHEADER: uncompressed bottom-up RGB.
    bitmap_header = struct.pack(
        '<IiiHHIIiiII', 40, width, height, 1, 24, 0, frame_size, 0, 0, 0, 0,
    )
    header = chunk(b'LIST', b'hdrl' +
                   chunk(b'avih', main_header) +
                   chunk(b'LIST', b'strl' +
                         chunk(b'strh', stream_header) +
                         chunk(b'strf', bitmap_header)))
    frame_chunks = [chunk(b'00db', data) for data in frames]
    movi = chunk(b'LIST', b'movi' + b''.join(frame_chunks))
    offsets = []
    position = 4  # index offsets are relative to the 'movi' FOURCC.
    for data in frame_chunks:
        offsets.append(position)
        position += len(data)
    index = chunk(
        b'idx1', b''.join(
            struct.pack('<4sIII', b'00db', 0x10, offset, frame_size)
            for offset in offsets
        ),
    )
    return chunk(b'RIFF', b'AVI ' + header + movi + index)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: create-fixture.py OUTPUT.avi')
    path = Path(sys.argv[1])
    if path.suffix.lower() != '.avi':
        raise SystemExit('Refusing to write a non-AVI fixture')
    path.write_bytes(avi_fixture())
