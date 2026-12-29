#!/usr/bin/env python3
"""Static Drive audio: store a file as static sound, and get it back."""
import argparse, array, cmath, math, os, random, shutil, struct, subprocess, sys, wave, zlib

from static_video import K, NSYM, rs_decode, rs_encode, seal, unseal

RATE = 44100
# Fast mode: 256 tones, 2 bits each, stored as phase changes
N, CP, LO, NC, NSYMB, B = 1024, 256, 24, 256, 32, 8
SYM = N + CP
BYTES, CAP, HEAD = NSYMB * NC // 4, B * K, 16
PART, FRAME = CAP - HEAD, (NSYMB + 1) * SYM
CH, LEAD, GAP = 4096, 4410, 1024
MASK = [(i * 151 + 43) & 255 for i in range(BYTES)]
# Tough mode: slow tones, rate-1/3 convolutional code, a chirp on every packet
TN, TCP, TCH, TG, TD = 2048, 2048, 16384, 1024, 64
TS, TB = TN + TCP, TD + 14
STEPS = TB * 8 + 6
TSY = -(-STEPS * 3 // 16)
TLEN, CODE = TCH + TG + TSY * TS, TSY * 16
TONES = [33 + 7 * k for k in range(32)]
OUT = [tuple(bin(r & p).count("1") & 1 for p in (0o133, 0o171, 0o165)) for r in range(128)]
step = math.floor(CODE * 0.382 + 0.5)
while math.gcd(step, CODE) > 1:
    step += 1
PERM = [i * step % CODE for i in range(CODE)]


def scrambler():
    r, out = 0xACE1, []
    for _ in range(TB):
        v = 0
        for _ in range(8):
            r = (r >> 1) ^ (0xB400 if r & 1 else 0)
            v = v << 1 | r & 1
        out.append(v)
    return out


SCR = scrambler()
PLANS = {}


def fft(values, inverse=False):
    n = len(values)
    if (n, inverse) not in PLANS:
        bits = n.bit_length() - 1
        order = [int(format(i, f"0{bits}b")[::-1], 2) for i in range(n)]
        sign = 2j if inverse else -2j
        twiddles, size = [], 2
        while size <= n:
            twiddles.append([cmath.exp(sign * math.pi * k / size) for k in range(size // 2)])
            size *= 2
        PLANS[n, inverse] = order, twiddles
    order, twiddles = PLANS[n, inverse]
    a = [values[i] for i in order]
    for w in twiddles:
        h = len(w)
        for i in range(0, n, 2 * h):
            top = a[i:i + h]
            low = [x * y for x, y in zip(a[i + h:i + 2 * h], w)]
            a[i:i + h] = [x + y for x, y in zip(top, low)]
            a[i + h:i + 2 * h] = [x - y for x, y in zip(top, low)]
    return a


def sweep(length, amp, f0, rate, fade):
    T = length / RATE
    out = []
    for i in range(length):
        t = i / RATE
        v = amp * math.sin(2 * math.pi * (f0 * t + rate * t * t / T))
        if fade:
            v *= min(1, i / 200, (length - i) / 200)
        out.append(v)
    return out


CHIRP = sweep(CH, 0.4, 1000, 4500, False)
TCHIRP = sweep(TCH, 0.35, 700, 2400, True)


def tone_block(size, tones):
    """tones: list of (bin, phase). Returns one block of real samples."""
    spec = [0j] * size
    for k, angle in tones:
        spec[k] = cmath.rect(1, angle)
        spec[size - k] = spec[k].conjugate()
    return [v.real for v in fft(spec, True)]


# ---------- fast mode ----------
def pack(idx, total, part):
    data = struct.pack(">HIIHI", 0x5341, idx, total, len(part), zlib.crc32(part)) + part
    data += os.urandom(CAP - len(data))
    out = bytearray(BYTES)
    for b in range(B):
        out[b:255 * B:B] = rs_encode(data[b * K:(b + 1) * K])
    for i in range(BYTES):
        out[i] = out[i] ^ MASK[i] if i < 255 * B else random.getrandbits(8)
    return out


def modulate(data):
    ph = [(k * k * 7 + k * 3) % 4 for k in range(NC)]
    out = []
    for s in range(NSYMB + 1):
        tones = []
        for k in range(NC):
            if s:
                i = (s - 1) * NC + k
                two = data[i >> 2] >> (6 - 2 * (i % 4)) & 3
                ph[k] = (ph[k] + (0, 1, 3, 2)[two]) % 4
            tones.append((LO + k, ph[k] * math.pi / 2 + math.pi / 4))
        block = tone_block(N, tones)
        out += [v * 0.008 for v in block[-CP:] + block]
    return out


def take(x, start, length):
    part = [v for v in x[start:start + length]]
    return part + [0] * (length - len(part))


def demodulate(x, at):
    out, prev = bytearray(BYTES), None
    for s in range(NSYMB + 1):
        spec = fft(take(x, at + s * SYM + CP // 2, N))[LO:LO + NC]
        if s:
            for k in range(NC):
                d = spec[k] * prev[k].conjugate()
                if abs(d.real) >= abs(d.imag):
                    q = 0 if d.real >= 0 else 2
                else:
                    q = 1 if d.imag >= 0 else 3
                i = (s - 1) * NC + k
                out[i >> 2] |= (0, 1, 3, 2)[q] << (6 - 2 * (i % 4))
        prev = spec
    return out


def unpack(raw):
    blocks = [rs_decode(bytes(raw[i] ^ MASK[i] for i in range(b, 255 * B, B))) for b in range(B)]
    if None in blocks:
        return None
    data = b"".join(blocks)
    magic, idx, total, size, crc = struct.unpack(">HIIHI", data[:HEAD])
    part = data[HEAD:HEAD + size]
    if magic != 0x5341 or size > PART or zlib.crc32(part) != crc:
        return None
    return idx, total, part


def collect_fast(x, got):
    size = 1 << 16
    spec = fft(take(x, 0, size))
    ref = fft(CHIRP + [0] * (size - CH))
    corr = fft([a * b.conjugate() for a, b in zip(spec, ref)], True)
    start = max(range(min(RATE, len(x))), key=lambda i: abs(corr[i].real)) + CH + GAP
    i, total = 0, None
    while start + i * FRAME < len(x) - SYM and (total is None or i < total):
        r = unpack(demodulate(x, start + i * FRAME))
        if r:
            total = r[1]
            got[r[0]] = r[2]
            print(f"\rread {len(got)}/{total} parts", end="", flush=True)
        elif not got and i >= 2:
            break  # this is not a fast mode recording
        i += 1
    return total


# ---------- tough mode ----------
def tough_packet(idx, total, part):
    d = bytearray(struct.pack(">IIH", idx, total, len(part)) + part.ljust(TD, b"\0"))
    d += struct.pack(">I", zlib.crc32(bytes(d)))
    d = [a ^ b for a, b in zip(d, SCR)]
    coded, reg, n = [0] * CODE, 0, 0
    for i in range(STEPS):
        bit = d[i >> 3] >> (7 - i % 8) & 1 if i < TB * 8 else 0
        reg = (reg >> 1) | (bit << 6)
        for o in OUT[reg]:
            coded[PERM[n]] = o
            n += 1
    out = TCHIRP + [0] * TG
    for s in range(TSY):
        tones = [(TONES[g * 4 + coded[s * 16 + g * 2] * 2 + coded[s * 16 + g * 2 + 1]],
                  (g * g * 5 + s * 3 + g) * 0.7) for g in range(8)]
        block = tone_block(TN, tones)
        for i in range(TS):
            out.append(block[(i + TN - TCP) % TN] * 0.062 * min(1, i / 64, (TS - i) / 64))
    return out


def tough_decode(x, at):
    energy = []
    for s in range(TSY):
        spec = fft(take(x, at + TCH + TG + s * TS + 1536, TN))
        energy.append([abs(spec[b]) ** 2 for b in TONES])
    floor = [sorted(e[k] for e in energy)[TSY >> 1] + 1e-12 for k in range(32)]
    soft = []
    for e in energy:
        for g in range(0, 32, 4):
            m = [math.sqrt(e[g + t] / floor[g + t]) for t in range(4)]
            total = sum(m) + 1e-12
            soft.append((max(m[2], m[3]) - max(m[0], m[1])) / total)
            soft.append((max(m[1], m[3]) - max(m[0], m[2])) / total)
    score = [0.0] + [-1e18] * 63
    back = []
    for i in range(STEPS):
        l0, l1, l2 = (soft[PERM[i * 3 + j]] for j in range(3))
        nxt, came = [-1e18] * 64, [0] * 64
        for state in range(64):
            for bit in (0, 1):
                reg = state | (bit << 6)
                o = OUT[reg]
                v = score[state] + (l0 if o[0] else -l0) + (l1 if o[1] else -l1) + (l2 if o[2] else -l2)
                if v > nxt[reg >> 1]:
                    nxt[reg >> 1], came[reg >> 1] = v, state & 1
        score = nxt
        back.append(came)
    d, state = bytearray(TB), 0
    for i in range(STEPS - 1, -1, -1):
        if i < TB * 8 and state >> 5:
            d[i >> 3] |= 128 >> (i % 8)
        state = ((state << 1) & 63) | back[i][state]
    d = bytes(a ^ b for a, b in zip(d, SCR))
    idx, total, size = struct.unpack(">IIH", d[:10])
    if zlib.crc32(d[:-4]) != struct.unpack(">I", d[-4:])[0] or size > TD or idx >= total:
        return None
    return idx, total, d[10:10 + size]


def find_chirps(x):
    size = 1 << 16
    hop = size - TCH
    ref = [v.conjugate() for v in fft(TCHIRP + [0] * (size - TCH))]
    strength = sum(v * v for v in TCHIRP)
    hits = []
    for o in range(0, len(x), hop):
        block = take(x, o, size)
        power = [0]
        for v in block:
            power.append(power[-1] + v * v)
        corr = fft([a * b for a, b in zip(fft(block), ref)], True)
        for i in range(min(hop, len(x) - o)):
            q = abs(corr[i].real / size) / math.sqrt(strength * max(power[i + TCH] - power[i], 0) + 1e-9)
            if q > 0.035:
                hits.append((q, o + i))
        print(f"\rsearching {min(100, 100 * (o + hop) // len(x))}%", end="", flush=True)
    picked = []
    for _, at in sorted(hits, reverse=True):
        if all(abs(p - at) >= TLEN * 0.8 for p in picked):
            picked.append(at)
    return sorted(picked)


def collect_tough(x, got):
    total = None
    for at in find_chirps(x):
        r = tough_decode(x, at)
        if r:
            total = r[1]
            got[r[0]] = r[2]
            print(f"\rread {len(got)}/{total} packets   ", end="", flush=True)
    return total


# ---------- files ----------
def encode(src, dst, tough, copies, phrase=None):
    name = os.path.basename(src).encode()[-200:]
    with open(src, "rb") as f:
        data = bytes([len(name)]) + name + f.read()
    if phrase:
        data = seal(data, phrase)
    size = TD if tough else PART
    total = -(-len(data) // size)
    seconds = total * copies * ((TLEN + LEAD) / RATE if tough else FRAME / RATE)
    print(f"audio length will be about {seconds / 60:.1f} minutes")
    with wave.open(dst, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)

        def write(x):
            pcm = array.array("h", [int(max(-1, min(1, v)) * 32767) for v in x])
            if sys.byteorder == "big":
                pcm.byteswap()
            w.writeframes(pcm.tobytes())

        write([0] * LEAD)
        for c in range(copies):
            if not tough:
                write(CHIRP + [0] * GAP)
            for i in range(total):
                part = data[i * size:(i + 1) * size]
                if tough:
                    write(tough_packet(i, total, part) + [0] * LEAD)
                else:
                    write(modulate(pack(i, total, part)))
                print(f"\rcopy {c + 1}/{copies}, {i + 1}/{total}", end="", flush=True)
            if not tough:
                write([0] * LEAD)
        write([0] * LEAD)
    print(f"\nwrote {dst}")


def load(path):
    try:
        with wave.open(path, "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                raise wave.Error
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        if not shutil.which("ffmpeg"):
            sys.exit("ffmpeg is needed to read this kind of audio file")
        cmd = ["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"]
        raw = subprocess.run(cmd, stdout=subprocess.PIPE, check=True).stdout
    pcm = array.array("h", raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        pcm.byteswap()
    return array.array("f", [v / 32768 for v in pcm])


def decode(sources, outdir, phrase=None):
    got, total = {}, None
    for src in sources:
        x = load(src)
        total = collect_fast(x, got) or collect_tough(x, got) or total
        if total and len(got) == total:
            break
    if not total or len(got) < total:
        sys.exit(f"\ncould not recover the file ({len(got)}/{total or '?'} pieces); add another recording or use more copies")
    data = b"".join(got[i] for i in range(total))
    data = unseal(data, phrase, sources[0])
    name = data[1:1 + data[0]].decode(errors="replace")
    name = os.path.basename(name.replace("\\", "/")) or "recovered.bin"
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, name)
    if os.path.exists(out):
        sys.exit(f"\n{out} already exists; choose another folder with -o")
    with open(out, "wb") as f:
        f.write(data[1 + data[0]:])
    print(f"\nwrote {out}")
    if getattr(unseal, "failed", False):
        sys.exit("error: wrong passphrase; the file written is junk")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["encode", "decode"])
    ap.add_argument("input", nargs="+", help="file (encode) or one or more recordings (decode)")
    ap.add_argument("-o", "--output", help="audio name (encode) or folder (decode)")
    ap.add_argument("--tough", action="store_true", help="survive noise and microphones; very slow")
    ap.add_argument("--copies", type=int, default=1, help="repeat the data (encode)")
    ap.add_argument("-p", "--passphrase", help="encrypt (encode) or unlock (decode)")
    a = ap.parse_args()
    if a.mode == "encode":
        if len(a.input) > 1:
            sys.exit("encode one file at a time (zip several together first)")
        encode(a.input[0], a.output or a.input[0] + ".wav", a.tough, max(1, a.copies),
               a.passphrase)
    else:
        decode(a.input, a.output or "recovered", a.passphrase)
