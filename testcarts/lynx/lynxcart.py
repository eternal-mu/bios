# SPDX-License-Identifier: MPL-2.0
"""Signer and cart builder for the Lynx test carts (public algorithm, public keys, nothing from any ROM).

A cart's loader is a list of frames. A frame is a count byte (256 - blocks) then `blocks` blocks of 51 bytes (1 to 5 blocks). Each block
carries 50 plaintext bytes. The algorithm and the constants are the ones published in lynx-encryption-tools
(https://github.com/dhuseby/lynx-encryption-tools, keys.h and lynxenc.c); the constants are fetched, never committed here:
`load_keys()` reads keys.h from $LYNX_KEYS, the user cache, or the pinned upstream commit.

The frame loop: after each frame the ROM looks at the frame's last plaintext byte.
Zero ends the load and control passes to `$0200`; anything else makes it read another frame. A cart whose last frame does not end in a zero
byte never hands off, so `build_cart` refuses one, and refuses a non-final frame that ends in zero (the ROM would stop there).

Encrypt one block (plaintext p[0..49], accumulator `acc` = the last plaintext byte of the previous block, 0 for the first block of a frame):
a 51-byte big-endian number whose bytes are 0x15, p[49]-p[48], ..., p[1]-p[0], p[0]-acc (mod 256 each), raised to the private exponent
modulo N, written little-endian. Decrypt is the inverse the boot ROM performs: the block as a little-endian number, cubed modulo N, the
51st byte dropped, then a running sum.
"""
from __future__ import annotations

import os
import random
import re
import urllib.request
from typing import List, Optional, Sequence, Tuple

ENC = 51
PLAIN = 50
MAX_BLOCKS = 5
CART_SIZE = 128 * 1024
PIN = "3f04b820c54264ab2986800465d9c374bcdbf600"
KEYS_URL = "https://raw.githubusercontent.com/dhuseby/lynx-encryption-tools/%s/keys.h" % PIN
CACHE = os.path.join("~", ".cache", "reliabios", "lynx", "keys.h")


def keys_path(fetch: bool = True) -> Optional[str]:
    """Path of keys.h: $LYNX_KEYS, else the user cache (fetched from the pinned commit when missing and `fetch`), else None."""
    env = os.environ.get("LYNX_KEYS")
    if env:
        return env if os.path.exists(env) else None
    path = os.path.expanduser(CACHE)
    if os.path.exists(path):
        return path
    if not fetch:
        return None
    try:
        with urllib.request.urlopen(KEYS_URL, timeout=30) as r:
            data = r.read()
    except OSError:
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)
    return path


def _array(text: str, name: str) -> bytes:
    m = re.search(r"%s\s*\[[^\]]*\]\s*=\s*\{([^}]*)\}" % re.escape(name), text)
    if not m:
        raise ValueError("keys.h has no %s" % name)
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", m.group(1)))


def load_keys(path: Optional[str] = None) -> Tuple[int, int]:
    """(modulus N, private exponent d) from keys.h, as integers. Raises FileNotFoundError when keys.h is unavailable."""
    path = path or keys_path()
    if not path:
        raise FileNotFoundError("lynx keys.h not available (set LYNX_KEYS or allow the fetch from %s)" % KEYS_URL)
    with open(path, "r", encoding="ascii", errors="replace") as f:
        text = f.read()
    n, d = _array(text, "lynx_public_mod"), _array(text, "lynx_private_exp")
    if len(n) != ENC or len(d) != ENC:
        raise ValueError("keys.h arrays are not %d bytes" % ENC)
    return int.from_bytes(n, "big"), int.from_bytes(d, "big")


def encrypt_block(plain: bytes, acc: int, n: int, d: int) -> bytes:
    assert len(plain) == PLAIN
    buf = bytearray([0x15])
    for i in range(PLAIN - 1, 0, -1):
        buf.append((plain[i] - plain[i - 1]) & 0xFF)
    buf.append((plain[0] - acc) & 0xFF)
    value = int.from_bytes(buf, "big")
    assert value < n
    return pow(value, d, n).to_bytes(ENC, "big")[::-1]


def decrypt_block(enc: bytes, prev: int, n: int) -> Tuple[bytes, int, bool]:
    """(50 plaintext bytes, last plaintext byte, padding byte was 0x15) for one 51-byte block, given the previous output byte."""
    assert len(enc) == ENC
    r = pow(int.from_bytes(enc, "little"), 3, n).to_bytes(ENC + 8, "little")
    out = bytearray()
    for k in range(PLAIN):
        prev = (prev + r[k]) & 0xFF
        out.append(prev)
    return bytes(out), prev, r[PLAIN] == 0x15


def terminate(plain: bytes) -> bytes:
    """`plain` with its last byte set to the zero that ends the load."""
    return plain[:-1] + b"\0"


def ends_load(plain: bytes) -> bool:
    """True when a frame with this plaintext ends the load (its last byte is zero)."""
    return bool(plain) and plain[-1] == 0


def encrypt_frame(plain: bytes, n: int, d: int) -> bytes:
    """A frame: count byte then the encrypted blocks. `plain` is 50 x blocks bytes."""
    if len(plain) % PLAIN or not 1 <= len(plain) // PLAIN <= MAX_BLOCKS:
        raise ValueError("a frame is 1 to %d blocks of %d bytes, got %d" % (MAX_BLOCKS, PLAIN, len(plain)))
    blocks = len(plain) // PLAIN
    out = bytearray([(256 - blocks) & 0xFF])
    for i in range(blocks):
        acc = plain[i * PLAIN - 1] if i else 0
        out += encrypt_block(plain[i * PLAIN:(i + 1) * PLAIN], acc, n, d)
    return bytes(out)


def decrypt_frame(frame: bytes, n: int) -> Tuple[bytes, int]:
    """(plaintext, bytes consumed) for the frame at the start of `frame`."""
    blocks = 256 - frame[0]
    if not 1 <= blocks <= MAX_BLOCKS:
        raise ValueError("count byte %02x is not 1 to %d blocks" % (frame[0], MAX_BLOCKS))
    prev, out = 0, bytearray()
    for i in range(blocks):
        plain, prev, ok = decrypt_block(frame[1 + i * ENC:1 + (i + 1) * ENC], prev, n)
        if not ok:
            raise ValueError("block %d does not decrypt (padding byte is not 0x15)" % i)
        out += plain
    return bytes(out), 1 + blocks * ENC


def pad(plain: bytes, blocks: Optional[int] = None, fill: int = 0xEA) -> bytes:
    """Pad plaintext with `fill` to whole blocks (or to `blocks`)."""
    want = blocks if blocks is not None else max(1, -(-len(plain) // PLAIN))
    if len(plain) > want * PLAIN:
        raise ValueError("plaintext of %d bytes does not fit %d blocks" % (len(plain), want))
    return plain + bytes([fill]) * (want * PLAIN - len(plain))


def build_cart(frames: Sequence[bytes], n: int, d: int, tail: bytes = b"", size: int = CART_SIZE, fill: int = 0xFF, strict: bool = True) -> bytes:
    """A raw cart image: the signed frames from address 0, then `tail` (plain bytes), then `fill` up to `size`. `strict` (the default)
    raises unless exactly the last frame ends the load (its last plaintext byte is zero); `strict=False` builds carts that never hand off."""
    if strict:
        ends = [ends_load(f) for f in frames]
        if not frames or ends[-1] is not True or any(ends[:-1]):
            raise ValueError("the last frame must end in a zero byte and no earlier frame may")
    data = b"".join(encrypt_frame(f, n, d) for f in frames) + tail
    if len(data) > size:
        raise ValueError("cart content is %d bytes, over %d" % (len(data), size))
    return data + bytes([fill]) * (size - len(data))


SPIN = bytes([0x4C, 0x00, 0x02])  # JMP $0200: probe A's whole plaintext, and the prefix of every fuzz loader


def fuzz_case(seed: int, index: int) -> Tuple[List[bytes], bytes]:
    """The plaintext frames and the plain tail of fuzz loader `index` for `seed`: 1 or 2 frames of 1 to 5 blocks, the first starts with
    JMP $0200 so the CPU holds there, the rest is random except the last byte of each frame (zero only on the last frame). Deterministic in (seed, index)."""
    rng = random.Random("lynx-fuzz/%d/%d" % (seed, index))
    frames = []
    count = rng.choice((1, 2))
    last = count - 1
    for f in range(count):
        blocks = rng.randint(1, MAX_BLOCKS)
        body = bytearray(rng.randbytes(blocks * PLAIN))
        if f == 0:
            body[:3] = SPIN
        body[-1] = 0 if f == last else (body[-1] or 1)    # only the last frame ends in the zero that ends the load
        frames.append(bytes(body))
    return frames, rng.randbytes(64)
