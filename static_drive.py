#!/usr/bin/env python3
"""Static Drive: store a file as a video of static, and get it back."""
import argparse, os, random, shutil, struct, subprocess, sys, tempfile, zlib

W, H, CELL = 1280, 720, 8
COLS, ROWS = W // CELL, H // CELL
NSYM, K, BLOCKS, HEAD = 32, 223, 7, 16
CAP = K * BLOCKS
PART = CAP - HEAD
RAW = COLS * ROWS // 8
USED = 255 * BLOCKS
MASK = bytes((i * 151 + 43) & 255 for i in range(RAW))

# Reed-Solomon over GF(256), 32 parity bytes per 255-byte block
EXP, LOG = [0] * 510, [0] * 256
x = 1
for i in range(255):
    EXP[i] = EXP[i + 255] = x
    LOG[x] = i
    x <<= 1
    if x & 256:
        x ^= 285


def mul(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def div(a, b):
    return EXP[LOG[a] + 255 - LOG[b]] if a else 0


GEN = [1]
for i in range(NSYM):
    n = GEN + [0]
    for j, g in enumerate(GEN):
        n[j + 1] ^= mul(g, EXP[i])
    GEN = n


def rs_encode(data):
    r = bytearray(data) + bytearray(NSYM)
    for i in range(K):
        c = r[i]
        if c:
            for j in range(1, NSYM + 1):
                r[i + j] ^= mul(GEN[j], c)
    r[:K] = data
    return r


def poly(p, x):
    y = 0
    for c in reversed(p):
        y = mul(y, x) ^ c
    return y


def rs_decode(m):
    """Return the corrected data bytes, or None if the block is too damaged."""
    S = []
    for i in range(NSYM):
        y, a = 0, i
        for b in m:
            y = (EXP[LOG[y] + a] if y else 0) ^ b
        S.append(y)
    if not any(S):
        return bytes(m[:K])
    C, P, L, s, last = [1], [1], 0, 1, 1
    for n in range(NSYM):
        d = S[n]
        for i in range(1, min(L + 1, len(C))):
            d ^= mul(C[i], S[n - i])
        if not d:
            s += 1
            continue
        T, f = C[:], div(d, last)
        C += [0] * (len(P) + s - len(C))
        for i, v in enumerate(P):
            C[i + s] ^= mul(f, v)
        if 2 * L <= n:
            L, P, last, s = n + 1 - L, T, d, 1
        else:
            s += 1
    if L > NSYM // 2:
        return None
    O = []
    for i in range(NSYM):
        v = 0
        for j in range(min(i + 1, len(C))):
            v ^= mul(S[i - j], C[j])
        O.append(v)
    deriv = [0 if i % 2 else v for i, v in enumerate(C[1:])]
    m, found = bytearray(m), 0
    for p in range(255):
        X, Xi = EXP[p], EXP[(255 - p) % 255]
        if poly(C, Xi):
            continue
        den = poly(deriv, Xi)
        if not den:
            return None
        m[254 - p] ^= mul(X, div(poly(O, Xi), den))
        found += 1
    return bytes(m[:K]) if found == L else None


def pack(idx, total, part):
    head = struct.pack(">HIIHI", 0x5344, idx, total, len(part), zlib.crc32(part))
    data = head + part
    data += os.urandom(CAP - len(data))
    out = bytearray(RAW)
    for b in range(BLOCKS):
        out[b:USED:BLOCKS] = rs_encode(data[b * K:(b + 1) * K])
    for i in range(USED):
        out[i] ^= MASK[i]
    out[USED:] = bytes(random.getrandbits(8) for _ in range(RAW - USED))
    return bytes(out)


def unpack(raw):
    plain = bytes(a ^ b for a, b in zip(raw, MASK))
    blocks = [rs_decode(plain[b:USED:BLOCKS]) for b in range(BLOCKS)]
    if None in blocks:
        return None
    data = b"".join(blocks)
    magic, idx, total, size, crc = struct.unpack(">HIIHI", data[:HEAD])
    part = data[HEAD:HEAD + size]
    if magic != 0x5344 or size > PART or zlib.crc32(part) != crc:
        return None
    return idx, total, part


def picture(bits):
    rows = []
    for y in range(ROWS):
        line = bytearray()
        for x in range(COLS):
            i = y * COLS + x
            line += (b"\xff" if bits[i >> 3] >> (7 - i % 8) & 1 else b"\0") * CELL
        rows.append(bytes(line) * CELL)
    return b"".join(rows)


def encode(src, dst):
    name = os.path.basename(src).encode()[-200:]
    prefix = bytes([len(name)]) + name
    total = -(-(len(prefix) + os.path.getsize(src)) // PART)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
           "-s", f"{W}x{H}", "-r", "10", "-i", "-", "-r", "30",
           "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", dst]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with open(src, "rb") as f:
        buf = prefix
        for idx in range(total):
            buf += f.read(PART - len(buf))
            ff.stdin.write(picture(pack(idx, total, buf)))
            buf = b""
            print(f"\rframe {idx + 1}/{total}", end="", flush=True)
    ff.stdin.close()
    if ff.wait():
        sys.exit("\nffmpeg failed")
    print(f"\nwrote {dst}")


def decode(src, outdir):
    cmd = ["ffmpeg", "-v", "error", "-i", src, "-vf", f"scale={W}:{H}",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    ff = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    seen, total, last = set(), None, None
    with tempfile.TemporaryFile() as tmp:
        while True:
            img = ff.stdout.read(W * H)
            if len(img) < W * H:
                break
            bits = bytearray(RAW)
            for i in range(COLS * ROWS):
                y, x = divmod(i, COLS)
                p = (y * CELL + 3) * W + x * CELL + 3
                if img[p] + img[p + 1] + img[p + W] + img[p + W + 1] > 512:
                    bits[i >> 3] |= 128 >> (i % 8)
            used = bytes(bits[:USED])
            if used == last:
                continue
            got = unpack(bits)
            if not got:
                continue
            last = used
            idx, total, part = got
            tmp.seek(idx * PART)
            tmp.write(part)
            seen.add(idx)
            print(f"\rrecovered {len(seen)}/{total}", end="", flush=True)
        ff.wait()
        if total is None or len(seen) < total:
            sys.exit("\ncould not recover every frame; try a higher quality copy")
        tmp.seek(0)
        name = tmp.read(tmp.read(1)[0]).decode(errors="replace")
        name = os.path.basename(name.replace("\\", "/")) or "recovered.bin"
        out = os.path.join(outdir, name)
        if os.path.exists(out):
            sys.exit(f"\n{out} already exists; choose another folder with -o")
        with open(out, "wb") as f:
            shutil.copyfileobj(tmp, f)
    print(f"\nwrote {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["encode", "decode"])
    ap.add_argument("input")
    ap.add_argument("-o", "--output", help="video name (encode) or folder (decode)")
    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not installed")
    if a.mode == "encode":
        encode(a.input, a.output or a.input + ".mp4")
    else:
        decode(a.input, a.output or ".")
