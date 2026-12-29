#!/usr/bin/env python3
"""Static Drive: store a file as a video of static, and get it back."""
import argparse, getpass, hashlib, hmac, io, os, shutil, struct, subprocess, sys, tempfile, unicodedata, zlib

SEALED = b"\xffSDE1"  # an unencrypted payload never starts with 0xff
ROUNDS = 600_000


def keys(phrase, salt):
    phrase = unicodedata.normalize("NFC", phrase).encode()
    k = hashlib.pbkdf2_hmac("sha256", phrase, salt, ROUNDS, 64)
    return k[:32], k[32:]


def stream(key, salt, data):
    """XOR data with an HMAC-SHA256 counter keystream."""
    out = bytearray()
    for i in range(0, len(data), 65536):
        part = data[i:i + 65536]
        pad = hashlib.pbkdf2_hmac("sha256", key, salt + struct.pack(">I", i >> 16), 1, len(part))
        out += (int.from_bytes(part, "big") ^ int.from_bytes(pad, "big")).to_bytes(len(part), "big")
    return bytes(out)


def seal(data, phrase):
    salt = os.urandom(16)
    ek, mk = keys(phrase, salt)
    body = SEALED + salt + stream(ek, salt, data)
    return body + hmac.new(mk, body, "sha256").digest()


def unseal(blob, phrase, src):
    """Return the payload, asking for the passphrase if it is encrypted."""
    if not blob.startswith(SEALED):
        return blob
    if phrase is None:
        phrase = getpass.getpass("\npassphrase: ")
    salt = blob[5:21]
    ek, mk = keys(phrase, salt)
    if not hmac.compare_digest(hmac.new(mk, blob[:-32], "sha256").digest(), blob[-32:]):
        # wrong passphrase: hand back junk, named after the input file
        unseal.failed = True
        name = os.path.splitext(os.path.basename(src))[0].encode()[-200:] or b"junk"
        return bytes([len(name)]) + name + stream(ek, salt, blob[21:-32])
    return stream(ek, salt, blob[21:-32])

W, H, CELL = 1280, 720, 8
COLS, ROWS = W // CELL, H // CELL
NSYM, K, BLOCKS, HEAD = 32, 223, 7, 16
CAP = K * BLOCKS
PART = CAP - HEAD
RAW = COLS * ROWS // 8
USED = 255 * BLOCKS
OLD_MASK = bytes((i * 151 + 43) & 255 for i in range(RAW))  # for older videos


def noise(n, x=0x2545F491):
    """Fixed pseudorandom bytes (xorshift32), so repetitive files still look like static."""
    out = bytearray()
    for _ in range(n):
        x ^= x << 13 & 0xFFFFFFFF
        x ^= x >> 17
        x ^= x << 5 & 0xFFFFFFFF
        out.append(x >> 24)
    return bytes(out)


MIN_FRAMES = 50  # short files repeat, so the static keeps moving for 5 seconds


def mask_for(k):
    """A different pattern for each of 256 frame numbers."""
    return noise(RAW, 0x2545F491 ^ (k * 0x9E3779B1 & 0xFFFFFFFF))


MASK = mask_for(0)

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


def pack(idx, total, part, k=0):
    head = struct.pack(">HIIHI", 0x5344, idx, total, len(part), zlib.crc32(part))
    data = head + part
    data += os.urandom(CAP - len(data))
    out = bytearray(RAW)
    for b in range(BLOCKS):
        out[b:USED:BLOCKS] = rs_encode(data[b * K:(b + 1) * K])
    for i, m in enumerate(mask_for(k)[:USED]):
        out[i] ^= m
    # the frame number, 15 times over, written so the bottom row moves too
    out[USED:] = bytes((k * (91 + 2 * j) + m) & 255 for j, m in enumerate(MASK[USED:]))
    return bytes(out)


def unpack(raw):
    spare = list(enumerate(zip(raw[USED:], MASK[USED:])))
    votes = [(v - m) * pow(91 + 2 * j, -1, 256) & 255 for j, (v, m) in spare]
    older = [v ^ m for j, (v, m) in spare]
    k, old_k = (max(set(x), key=x.count) for x in (votes, older))
    for n in dict.fromkeys((k, old_k, 0, None)):
        mask = OLD_MASK if n is None else mask_for(n)
        plain = bytes(a ^ b for a, b in zip(raw, mask))
        blocks = []
        for b in range(BLOCKS):
            block = rs_decode(plain[b:USED:BLOCKS])
            if block is None:
                break
            blocks.append(block)
        if len(blocks) < BLOCKS:
            continue
        data = b"".join(blocks)
        magic, idx, total, size, crc = struct.unpack(">HIIHI", data[:HEAD])
        part = data[HEAD:HEAD + size]
        if magic == 0x5344 and size <= PART and zlib.crc32(part) == crc:
            return idx, total, part
    return None


def picture(bits):
    rows = []
    for y in range(ROWS):
        line = bytearray()
        for x in range(COLS):
            i = y * COLS + x
            line += (b"\xff" if bits[i >> 3] >> (7 - i % 8) & 1 else b"\0") * CELL
        rows.append(bytes(line) * CELL)
    return b"".join(rows)


def encode(src, dst, phrase=None):
    name = os.path.basename(src).encode()[-200:]
    prefix = bytes([len(name)]) + name
    if phrase:
        with open(src, "rb") as f:
            source = io.BytesIO(seal(prefix + f.read(), phrase))
        prefix, size = b"", len(source.getvalue())
    else:
        source, size = open(src, "rb"), os.path.getsize(src)
    total = -(-(len(prefix) + size) // PART)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
           "-s", f"{W}x{H}", "-r", "10", "-i", "-", "-r", "30",
           "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", dst]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with source as f:
        def read_parts():
            buf = prefix
            for _ in range(total):
                buf += f.read(PART - len(buf))
                yield buf
                buf = b""

        parts = read_parts()
        frames = max(total, MIN_FRAMES)
        if total < MIN_FRAMES:
            saved = list(parts)
            parts = (saved[i % total] for i in range(frames))
        for i, part in enumerate(parts):
            ff.stdin.write(picture(pack(i % total, total, part, i % 256)))
            print(f"\rframe {i + 1}/{frames}", end="", flush=True)
    ff.stdin.close()
    if ff.wait():
        sys.exit("\nffmpeg failed")
    print(f"\nwrote {dst}")


def decode(src, outdir, phrase=None):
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
        if tmp.read(len(SEALED)) == SEALED:
            tmp.seek(0)
            tmp_data = io.BytesIO(unseal(tmp.read(), phrase, src))
        else:
            tmp_data = tmp
        tmp_data.seek(0)
        name = tmp_data.read(tmp_data.read(1)[0]).decode(errors="replace")
        name = os.path.basename(name.replace("\\", "/")) or "recovered.bin"
        os.makedirs(outdir, exist_ok=True)
        out = os.path.join(outdir, name)
        if os.path.exists(out):
            sys.exit(f"\n{out} already exists; choose another folder with -o")
        with open(out, "wb") as f:
            shutil.copyfileobj(tmp_data, f)
    print(f"\nwrote {out}")
    if getattr(unseal, "failed", False):
        sys.exit("error: wrong passphrase; the file written is junk")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["encode", "decode"])
    ap.add_argument("input")
    ap.add_argument("-o", "--output", help="video name (encode) or folder (decode)")
    ap.add_argument("-p", "--passphrase", help="encrypt (encode) or unlock (decode)")
    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not installed")
    if a.mode == "encode":
        encode(a.input, a.output or a.input + ".mp4", a.passphrase)
    else:
        decode(a.input, a.output or ".", a.passphrase)
