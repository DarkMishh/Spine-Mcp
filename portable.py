"""Relocate the image field in single-skeleton Spine 3.8.75 CLI output."""
import os
from pathlib import Path
import zlib


def _string(value):
    # Kryo UTF-8 length counts UTF-16 units plus one.
    if not value.isascii() or len(value) >= 8191:
        raise ValueError("Unsupported path encoding")
    if 2 <= len(value) <= 63:
        return value[:-1].encode("ascii") + bytes([ord(value[-1]) | 128])
    n = len(value) + 1
    prefix = bytes([128 + n]) if n < 64 else bytes([192 + n % 64, n >> 6])
    return prefix + value.encode("ascii")


def relocate(project: Path, images: Path):
    """Return new bytes without writing the source. Reject unfamiliar layouts."""
    data = zlib.decompress(project.read_bytes(), -15)
    if not data.startswith(b"\x11\xb0 \xb0 3.8.7\xb5"):
        raise ValueError("Unsupported Spine project version")
    tag = b"\x02\x01\x03\x01"
    start = data.index(tag, 10, 256) + len(tag)
    end = data.index(b"\x04\x0f", start, start + 8194)
    field = data[start:end]
    if field[0] < 128:
        raw = field[:-1] + bytes([field[-1] & 127])
    else:
        raw = field[2 if field[0] >= 192 else 1:]
        if _string(raw.decode("ascii")) != field:
            raise ValueError("Unexpected image field")
    if not raw or _string(raw.decode("ascii")) != field:
        raise ValueError("Unrecognized image encoding")
    old = Path(raw.decode("ascii"))
    if not old.is_absolute():
        raise ValueError("Expected an absolute CLI image path")
    relative = Path(os.path.relpath(images, project.parent)).as_posix()
    data = data[:start] + _string(relative) + data[end:]
    # CLI also sets the audio folder to the source directory by default.
    audio = b'\x21\x00\x22\x01' + _string(str(old.parent)) + b'#\x01'
    if data.count(audio) == 1:
        data = data.replace(audio, b'\x21\x00\x22\x01' + _string(str(Path(relative).parent.as_posix())) + b'#\x01')
    return zlib.compress(data, level=6, wbits=-15)

