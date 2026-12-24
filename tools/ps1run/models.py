# SPDX-License-Identifier: MPL-2.0
"""The documented behaviour the call checks are judged against: psx-spx, Kernel chapter (public), and where programs
expect otherwise, that. Nothing here was taken from a BIOS."""
import re


BLANKS = b"\t\n\v\f\r "


def _digit(c):
    if 0x30 <= c <= 0x39:
        return c - 0x30
    if 0x41 <= c <= 0x5a or 0x61 <= c <= 0x7a:
        return (c | 0x20) - 0x61 + 10
    return 99


def _convert(text, base, signed):
    """(value, offset of the first byte not taken). Prefixes 0x, 0b and o override the base; '+' is not a sign."""
    s = text + b"\0"
    at = 0
    while s[at] in BLANKS:
        at += 1
    negative = signed and s[at] == 0x2d
    at += negative
    if not 2 <= base <= 36:
        base = 10
    head = s[at:at + 2].lower()
    if head == b"0x":
        base, at = 16, at + 2
    elif head == b"0b":
        base, at = 2, at + 2
    elif head[:1] == b"o":
        base, at = 8, at + 1
    value = 0
    while _digit(s[at]) < base:
        value = (value * base + _digit(s[at])) & 0xffffffff
        at += 1
    return (-value if negative else value), at      # the end address is where the first byte that was not taken is


def strtol(text, base):
    return _convert(text, base, True)


def strtoul(text, base):
    return _convert(text, base, False)


def todigit(c):
    c &= 0xff
    d = _digit(c)
    return d if d < 36 else 0x98967f


def rand_sequence(seed, n):
    out, x = [], seed
    for _ in range(n):
        x = (x * 0x41c64e6d + 0x3039) & 0xffffffff
        out.append((x >> 16) & 0x7fff)
    return out


def _sx(c):
    return c - 256 if c > 127 else c


def strcmp(a, b, limit=None):
    a, b = a + b"\0", b + b"\0"
    for i in range(limit if limit is not None else len(a)):
        if a[i] != b[i]:
            return _sx(a[i]) - _sx(b[i])
        if not a[i]:
            break
    return 0


def memcmp(a, b, n):
    """Bugged: the difference returned is that of the bytes after the first mismatch."""
    for i in range(n):
        if a[i] != b[i]:
            return a[i + 1] - b[i + 1]
    return 0


def strstr(s, sub):
    """Offset or None: after a partial match fails the search goes on past the byte that broke it; a one-byte needle that
    occurs gives the start of the string; an empty string or needle gives nothing."""
    if not s or not sub:
        return None
    if len(sub) == 1:
        return 0 if sub in s else None
    at = 0
    while at < len(s):
        k = 0
        while k < len(sub) and at + k < len(s) and s[at + k] == sub[k]:
            k += 1
        if k == len(sub):
            return at
        at += k + 1
    return None


def printf_count(fmt, values):
    """What %n stores: the bytes the conversions before it produce, %% counting one; ordinary bytes are not counted."""
    values, count = list(values), 0
    for spec in re.findall(r"%[0-9]*[dxXuosc%]", fmt):
        if spec == "%%":
            count += 1
            continue
        value = values.pop(0)
        if spec[-1] == "c":
            value = chr(value)
        elif spec[-1] == "s":
            value = value.decode("latin-1")
        count += len(spec.replace("u", "d") % value)
    return count


def strtok(s, seps):
    """The fragments successive calls return, for a single separator: the first call may give an empty one, runs after that are skipped."""
    out, at = [], 0
    while at < len(s):
        end = at
        while end < len(s) and s[end] not in seps:
            end += 1
        out.append(s[at:end])
        at = end + 1
        while at < len(s) and s[at] in seps:
            at += 1
    return out


def strncpy(src, n):
    return src[:n].ljust(n, b"\0")


def c_abs(v):
    v &= 0xffffffff
    return (-v) & 0xffffffff if v & 0x80000000 else v


def atoi(text):
    """strtol with base 10, except that a leading zero digit means octal; "0x" and "0b" work as usual."""
    s = text.lstrip(BLANKS)
    negative = s[:1] == b"-"
    body = s[negative:]
    if body[:1] == b"0" and body[1:2].lower() not in (b"x", b"b"):
        value = _convert(body, 8, False)[0]
        return -value if negative else value
    return strtol(text, 10)[0]


def toupper(c):
    c &= 0xff
    return c - 32 if 0x61 <= c <= 0x7a else c


def tolower(c):
    c &= 0xff
    return c + 32 if 0x41 <= c <= 0x5a else c


def index(s, c):
    """Offset of the first c, the end for c = 0, None if it is not there."""
    at = (s + b"\0").find(bytes([c]))
    return None if at < 0 else at


def rindex(s, c):
    at = (s + b"\0").rfind(bytes([c]))
    return None if at < 0 else at


def strpbrk(s, seps):
    """Offset of the first byte of s that is in seps. Bugged: none found gives 0 (the start) unless s is empty (None)."""
    for i, c in enumerate(s):
        if c in seps:
            return i
    return 0 if s else None


def strncat(dst, src, n):
    """What the destination holds afterwards, for n >= 0."""
    return dst + src[:n] + b"\0"


def strcmp_null(a, b):
    """strcmp of two pointers of which at least one is null."""
    return 0 if not a and not b else -1 if not a else 1


def strspn(s, seps):
    """The leading run of bytes that are in seps."""
    n = 0
    while n < len(s) and s[n] in seps:
        n += 1
    return n


def strcspn(s, seps):
    n = 0
    while n < len(s) and s[n] not in seps:
        n += 1
    return n


def memmove(data, dst, src, n):
    """The buffer after memmove(dst, src, n), offsets into it."""
    out = bytearray(data)
    if src < dst < src + n:
        for i in range(n, -1, -1):              # from the end, the byte at offset n included
            out[dst + i] = out[src + i]
    else:
        for i in range(n):
            out[dst + i] = out[src + i]
    return bytes(out)


def _extended(byte):
    """A byte as the 32-bit word its signed value is."""
    byte &= 0xff
    return byte | 0xffffff00 if byte >= 0x80 else byte


def case_changes(v):
    """What toupper and tolower of v may return: two sets. Below 80h there is one answer each; from 80h the byte
    sign-extended, or the byte moved as a letter would be, kept to a byte first."""
    low = v & 0xff
    if low < 0x80:
        return {toupper(v)}, {tolower(v)}
    return {_extended(low), _extended(low - 0x20)}, {_extended(low), _extended(low + 0x20)}


class Tokens:
    """strtok's kernel buffer and the place the next token starts at. lost: that place has passed byte FFh, past which
    the kernel memory that follows is read, so nothing is judged until the next first call."""

    def __init__(self):
        self.buffer = bytearray(0x100)
        self.place, self.lost = None, False

    def _token(self, at, seps):
        end = at
        while self.buffer[end] and self.buffer[end] not in seps:
            end += 1
        separated = bool(self.buffer[end])
        self.buffer[end] = 0
        after = end + 1
        if separated and len(set(seps)) == 1:         # the run of it, then one more byte whatever it is
            while after < 0x100 and self.buffer[after] == seps[0]:
                self.buffer[after] = 0
                after += 1
            if after < 0x100:
                self.buffer[after] = 0
            after += 1
        self.place, self.lost = after, after >= 0x100
        return bytes(self.buffer[at:end])

    def first(self, text, seps):
        text = text[:0xff] + b"\0"
        self.buffer[:len(text)] = text
        if not text[0]:
            self.place, self.lost = None, False       # an empty string leaves no place
            return None
        return self._token(0, seps)

    def later(self, seps):
        at = self.place
        if at is None or at >= 0x100 or not self.buffer[at]:
            return None                               # moves nothing
        return self._token(at, seps)
