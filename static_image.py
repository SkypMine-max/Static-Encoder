#!/usr/bin/env python3
"""Static Drive image: store a file as a picture of static, and get it back."""
import argparse, hashlib, math, os, shutil, struct, subprocess, sys, tempfile, zlib

from static_video import K, rs_decode, rs_encode, seal, unseal

MAGIC = b"SDIM"
CELL, MARGIN, RING = 4, 4, 2  # black and white mode: pixels per square, white edge, black frame
BW_MAX = 300_000  # largest payload in black and white mode, in bytes


def scramble(data):
    """Make any data look like static (this is not encryption). Running it twice undoes it."""
    out = bytearray()
    for i in range(0, len(data), 65536):
        part = data[i:i + 65536]
        pad = hashlib.shake_256(b"static" + struct.pack(">I", i >> 16)).digest(len(part))
        out += (int.from_bytes(part, "big") ^ int.from_bytes(pad, "big")).to_bytes(len(part), "big")
    return bytes(out)


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def write_png(dst, side, rows):
    with open(dst, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 6))
                + chunk(b"IEND", b""))
    print(f"wrote {dst} ({side}x{side})")


def encode_bw(data, dst):
    """Big black and white squares with error correction, inside a frame."""
    if len(data) > BW_MAX:
        sys.exit(f"too big for --bw ({len(data)} bytes, limit {BW_MAX}); use colour mode or static_video.py")
    blocks = -(-len(data) // K)
    n = max(math.isqrt(blocks * 255 * 8 - 1) + 1, 49) | 1
    blocks = n * n // 8 // 255
    data += os.urandom(blocks * K - len(data))
    code = bytearray(blocks * 255)
    for b in range(blocks):  # interleaved, so one damaged area is shared between blocks
        code[b::blocks] = rs_encode(data[b * K:(b + 1) * K])
    size = (n * n + 7) // 8
    code = scramble(bytes(code) + os.urandom(size - len(code)))
    edge = MARGIN + RING + 1
    side = n + 2 * edge
    grid = [[0] * side for _ in range(side)]  # 1 = black
    for y in range(MARGIN, side - MARGIN):
        for x in range(MARGIN, side - MARGIN):
            if min(x, y) < MARGIN + RING or max(x, y) >= side - MARGIN - RING:
                grid[y][x] = 1
    for x in range(0, n, 2):  # ruler along the top, used to count the squares
        grid[edge - 1][edge + x] = 1
    for i in range(n * n):
        grid[edge + i // n][edge + i % n] = code[i >> 3] >> (7 - i % 8) & 1
    rows = []
    for line in grid:
        row = b"".join((b"\0" if v else b"\xff") * (3 * CELL) for v in line)
        rows += [row] * CELL
    write_png(dst, side * CELL, rows)


def decode_bw(w, h, pixels):
    """Find the frame, even in a screenshot, and read the squares. None if there is none."""
    dark = bytes(1 if v < 128 else 0 for v in pixels[1::3])
    found = []
    for y in range(h):
        row = dark[y * w:(y + 1) * w]
        start = row.find(1)
        while start >= 0:
            end = row.find(0, start)
            if end < 0:
                break
            if start and end - start > max(100, w * 0.4):
                found.append((y, start, end))
            start = row.find(1, end)
    if not found:
        return None
    spans = [(a, b) for _, a, b in found]
    left, right = max(set(spans), key=spans.count)
    ys = [y for y, a, b in found if abs(a - left) <= 2 and abs(b - right) <= 2]
    top, bottom = min(ys), max(ys) + 1
    middle = dark[(top + bottom) // 2 * w:((top + bottom) // 2 + 1) * w]
    thick = middle.find(0, left) - left
    if thick < 2:
        return None
    y = int(top + thick * (1 + 0.5 / RING))
    ruler = dark[y * w + left + thick:y * w + right - thick]
    n = sum(a != b for a, b in zip(ruler, ruler[1:])) - 1
    if n < 49 or n % 2 == 0:
        return None
    total = n + 2 * (RING + 1)
    cw, ch = (right - left) / total, (bottom - top) / total
    code = bytearray((n * n + 7) // 8)
    for i in range(n * n):
        x = int(left + (RING + 1 + i % n + 0.5) * cw)
        y = int(top + (RING + 1 + i // n + 0.5) * ch)
        if dark[y * w + x]:
            code[i >> 3] |= 128 >> (i % 8)
    code = scramble(bytes(code))
    blocks = n * n // 8 // 255
    out = []
    for b in range(blocks):
        part = rs_decode(code[:blocks * 255][b::blocks])
        if part is None:
            return None
        out.append(part)
    return b"".join(out)


def encode(src, dst, phrase, bw=False):
    name = os.path.basename(src).encode()[-200:]
    with open(src, "rb") as f:
        data = bytes([len(name)]) + name + f.read()
    if phrase:
        data = seal(data, phrase)
    data = MAGIC + struct.pack(">QI", len(data), zlib.crc32(data)) + data
    if bw:
        return encode_bw(data, dst)
    side = math.isqrt((len(data) - 1) // 3) + 1
    row = side * 3
    pixels = scramble(data + os.urandom(side * row - len(data)))
    write_png(dst, side, (pixels[i:i + row] for i in range(0, len(pixels), row)))


def to_png(src, dst):
    """Convert another picture format to PNG. This only works if no pixels were lost."""
    if shutil.which("sips"):  # built into macOS
        cmd = ["sips", "-s", "format", "png", src, "--out", dst]
    elif shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-frames:v", "1", "-pix_fmt", "rgb24", dst]
    else:
        sys.exit("this is not a PNG; install ffmpeg so it can be converted")
    if subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode or not os.path.exists(dst):
        sys.exit("could not convert this picture to PNG")


def read_pixels(path):
    with open(path, "rb") as f:
        png = f.read()
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        with tempfile.TemporaryDirectory() as tmp:
            converted = os.path.join(tmp, "converted.png")
            to_png(os.path.abspath(path), converted)
            return read_pixels(converted)
    at, idat, head = 8, [], None
    while at + 8 <= len(png):
        size = struct.unpack(">I", png[at:at + 4])[0]
        kind, body = png[at + 4:at + 8], png[at + 8:at + 8 + size]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        at += size + 12
    w, h, depth, color, _, _, interlace = head
    if depth != 8 or color not in (2, 6) or interlace:
        raise SystemExit(f"unsupported PNG (bit depth {depth}, color type {color}, interlace {interlace}); "
                         "need 8-bit RGB or RGBA, not interlaced")
    print(f"picture is {w}x{h}")
    bpp = 3 if color == 2 else 4
    stride = w * bpp
    lines = zlib.decompress(b"".join(idat))
    prev, out = bytearray(stride), bytearray()
    for y in range(h):
        start = y * (stride + 1)
        kind, row = lines[start], bytearray(lines[start + 1:start + 1 + stride])
        for i in range(stride):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                row[i] = (row[i] + a) & 255
            elif kind == 2:
                row[i] = (row[i] + b) & 255
            elif kind == 3:
                row[i] = (row[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = row
        if bpp == 4:
            row = bytearray(row)
            del row[3::4]
        out += row
    return w, h, bytes(out)


def decode(src, outdir, phrase):
    try:
        w, h, pixels = read_pixels(src)
        data = decode_bw(w, h, pixels)
        if data is None or data[:4] != MAGIC:
            data = scramble(pixels)
        magic, size, crc = struct.unpack(">4sQI", data[:16])
        data = data[16:16 + size]
        assert magic == MAGIC and len(data) == size and zlib.crc32(data) == crc
    except (AssertionError, struct.error, zlib.error):
        sys.exit("cannot read this picture; it must be the original PNG, not edited or re-saved")
    data = unseal(data, phrase, src)
    name = data[1:1 + data[0]].decode(errors="replace")
    name = os.path.basename(name.replace("\\", "/")) or "recovered.bin"
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, name)
    if os.path.exists(out):
        sys.exit(f"{out} already exists; choose another folder with -o")
    with open(out, "wb") as f:
        f.write(data[1 + data[0]:])
    print(f"wrote {out}")
    if getattr(unseal, "failed", False):
        sys.exit("error: wrong passphrase; the file written is junk")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["encode", "decode"])
    ap.add_argument("input")
    ap.add_argument("-o", "--output", help="picture name (encode) or folder (decode)")
    ap.add_argument("-p", "--passphrase", help="encrypt (encode) or unlock (decode)")
    ap.add_argument("--bw", action="store_true",
                    help="black and white picture that survives screenshots (small files only)")
    a = ap.parse_args()
    if a.mode == "encode":
        encode(a.input, a.output or a.input + ".png", a.passphrase, a.bw)
    else:
        decode(a.input, a.output or "recovered", a.passphrase)
