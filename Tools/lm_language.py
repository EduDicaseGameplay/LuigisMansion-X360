#!/usr/bin/env python3
"""Luigi's Mansion for the Xbox 360: the Brazilian Portuguese language pack, from your own discs.

usage: python Tools/lm_language.py USA_DISC PTBR_DISC [--pal GameData/GLMP01_rev0] [--out Builds/lang]

USA_DISC is your North American disc (GLME01) and PTBR_DISC the Brazilian Portuguese translation, which is built
on it; each one an .rvz, an .iso/.gcm or a folder extracted with sys\\ and files\\. --pal is your European disc
as extracted for the build (the port runs on it). The pack goes to OUT\\lang\\pt: copy the lang folder next to
default.xex. The game then asks for the language when it starts (English or Portugues (Brasil)).

The translation is written over the American English text. The European disc keeps the same English text in its
own English slot (event dialogue /message/english, game_e.szp, Kawano\\ENGLISH, Ending\\english.szp), so each
translated file replaces the European file that holds the same American original. The four texts the
translation changed inside main.dol are listed for the game to patch in memory (dol.txt).

Plain Python 3, standard library only. Nothing is downloaded and no disc is changed."""
import argparse
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rvz_extract import Rvz, parse_fst, dol_size  # noqa: E402

US_ID, PAL_ID = b'GLME01', b'GLMP01'


def be32(b, o):
    return struct.unpack_from('>I', b, o)[0]


def sha1(b):
    return hashlib.sha1(b).hexdigest()


# ---------------------------------------------------------------------------------------------------------------
# Discs: an .rvz, a plain image (.iso/.gcm) or an extracted folder (sys\, files\)

class Plain:
    def __init__(self, path):
        self.f = open(path, 'rb')

    def read(self, off, length):
        self.f.seek(off)
        return self.f.read(length)


class Disc:
    def __init__(self, path):
        self.path = path
        if os.path.isdir(path):
            self.dir = path
            self.id = open(os.path.join(path, 'sys', 'boot.bin'), 'rb').read(6)
            self.files = {}
            root = os.path.join(path, 'files')
            for dp, dn, fn in os.walk(root):
                for n in fn:
                    p = os.path.join(dp, n)
                    self.files['/' + os.path.relpath(p, root).replace(os.sep, '/')] = p
            return
        self.dir = None
        head = open(path, 'rb').read(4)
        self.img = Rvz(path) if head == b'RVZ\x01' else Plain(path)
        hdr, self.dol_off, _, _, files = parse_fst(self.img)
        self.id = hdr[:6]
        self.files = {p if p.startswith('/') else '/' + p: (o, s) for p, o, s in files}

    def read(self, path):
        f = self.files.get(path)
        if f is None:
            return None
        if self.dir:
            return open(f, 'rb').read()
        return self.img.read(f[0], f[1])

    def dol(self):
        if self.dir:
            return open(os.path.join(self.dir, 'sys', 'main.dol'), 'rb').read()
        return self.img.read(self.dol_off, dol_size(self.img, self.dol_off))

    def names(self):
        return sorted(p for p in self.files if '/CVS/' not in p)


# ---------------------------------------------------------------------------------------------------------------
# Compression: Yaz0 and Yay0 (the disc uses both), with an LZ search close to Nintendo's ratio, so a rebuilt
# archive is about the size of the original (the game loads them into fixed heaps).

def yaz0_decode(src):
    size = be32(src, 4)
    out = bytearray()
    i = 16
    while len(out) < size:
        code = src[i]
        i += 1
        for _ in range(8):
            if len(out) >= size:
                break
            if code & 0x80:
                out.append(src[i])
                i += 1
            else:
                b1, b2 = src[i], src[i + 1]
                i += 2
                dist = ((b1 & 15) << 8 | b2) + 1
                n = b1 >> 4
                if n == 0:
                    n = src[i] + 0x12
                    i += 1
                else:
                    n += 2
                for _ in range(n):
                    out.append(out[-dist])
            code <<= 1
    return bytes(out)


def yay0_decode(src):
    size, link, chunk = struct.unpack_from('>III', src, 4)
    out = bytearray()
    mask_at, bits, mask = 16, 0, 0
    while len(out) < size:
        if bits == 0:
            mask = be32(src, mask_at)
            mask_at += 4
            bits = 32
        if mask & 0x80000000:
            out.append(src[chunk])
            chunk += 1
        else:
            v = struct.unpack_from('>H', src, link)[0]
            link += 2
            dist = (v & 0xFFF) + 1
            n = v >> 12
            if n == 0:
                n = src[chunk] + 18
                chunk += 1
            else:
                n += 2
            for _ in range(n):
                out.append(out[-dist])
        mask = (mask << 1) & 0xFFFFFFFF
        bits -= 1
    return bytes(out)


def unpack(data):
    if data[:4] == b'Yaz0':
        return 'Yaz0', yaz0_decode(data)
    if data[:4] == b'Yay0':
        return 'Yay0', yay0_decode(data)
    return None, data


def lz_tokens(raw):
    """Greedy LZ: (0, byte) literals and (dist, length) copies, 3..273 bytes within 4096."""
    n = len(raw)
    heads = {}
    out = []
    i = 0
    while i < n:
        best_len, best_dist = 0, 0
        if i + 3 <= n:
            key = raw[i:i + 3]
            cands = heads.get(key)
            if cands:
                lim = min(273, n - i)
                for p in reversed(cands[-64:]):
                    d = i - p
                    if d > 4096:
                        break
                    if raw[p + best_len:p + best_len + 1] != raw[i + best_len:i + best_len + 1] and best_len:
                        continue
                    k = 3
                    while k < lim and raw[p + k] == raw[i + k]:
                        k += 1
                    if k > best_len:
                        best_len, best_dist = k, d
                        if k == lim:
                            break
        step = best_len if best_len >= 3 else 1
        for j in range(i, min(i + step, n - 2)):
            lst = heads.setdefault(raw[j:j + 3], [])
            lst.append(j)
            if len(lst) > 128:
                del lst[:64]
        if best_len >= 3:
            out.append((best_dist, best_len))
        else:
            out.append((0, raw[i]))
        i += step
    return out


def yaz0_encode(raw):
    out = bytearray(b'Yaz0' + struct.pack('>I', len(raw)) + bytes(8))
    toks = lz_tokens(raw)
    for g in range(0, len(toks), 8):
        group = toks[g:g + 8]
        code_at = len(out)
        out.append(0)
        code = 0
        for k, (d, v) in enumerate(group):
            if d == 0:
                code |= 0x80 >> k
                out.append(v)
            else:
                dd = d - 1
                if v >= 0x12:
                    out += bytes(((dd >> 8) & 15, dd & 0xFF, v - 0x12))
                else:
                    out += bytes((((v - 2) << 4) | ((dd >> 8) & 15), dd & 0xFF))
        out[code_at] = code
    return bytes(out)


def yay0_encode(raw):
    toks = lz_tokens(raw)
    masks, links, chunks = [], bytearray(), bytearray()
    mask, bits = 0, 0
    for d, v in toks:
        if d == 0:
            mask |= 0x80000000 >> bits
            chunks.append(v)
        else:
            dd = d - 1
            if v >= 18:
                links += struct.pack('>H', dd)
                chunks.append(v - 18)
            else:
                links += struct.pack('>H', ((v - 2) << 12) | dd)
        bits += 1
        if bits == 32:
            masks.append(mask)
            mask, bits = 0, 0
    if bits:
        masks.append(mask)
    mask_bytes = b''.join(struct.pack('>I', m) for m in masks)
    link_at = 16 + len(mask_bytes)
    chunk_at = link_at + len(links)
    return b'Yay0' + struct.pack('>III', len(raw), link_at, chunk_at) + mask_bytes + bytes(links) + bytes(chunks)


def pack(kind, raw):
    data = yaz0_encode(raw) if kind == 'Yaz0' else yay0_encode(raw) if kind == 'Yay0' else raw
    back = unpack(data)[1]
    if back != raw:
        raise SystemExit('lm_language: internal error, %s round trip failed' % kind)
    return data


# ---------------------------------------------------------------------------------------------------------------
# RARC archives: members by path; a member's data replaced in place (tables kept, data laid out again in the
# original order, 32-byte aligned; the header's data and preload sizes recomputed).

class Rarc:
    def __init__(self, raw):
        if raw[:4] != b'RARC':
            raise ValueError('not an RARC archive')
        self.raw = raw
        self.data_at = 0x20 + be32(raw, 0x0C)
        nodes, node_at, entries, entry_at, _, str_at = struct.unpack_from('>6I', raw, 0x20)
        self.entry_at = entry_at + 0x20
        node_at += 0x20
        str_at += 0x20

        def name(off):
            return raw[str_at + off:raw.index(b'\0', str_at + off)].decode('ascii')

        self.files = {}  # path -> entry index
        self.paths = {}

        def walk(node, path, seen):
            count, first = struct.unpack_from('>HI', raw, node_at + node * 16 + 10)
            for e in range(first, first + count):
                _, _, attr, _, noff, at, size = struct.unpack_from('>HHBBHII', raw, self.entry_at + e * 20)
                nm = name(noff)
                if nm in ('.', '..'):
                    continue
                if attr & 0x02:
                    if at not in seen:
                        walk(at, path + '/' + nm, seen | {at})
                else:
                    p = path + '/' + nm
                    self.files[p] = e
                    self.paths[p.lower()] = p

        walk(0, '', {0})

    def entry(self, e):
        return struct.unpack_from('>HHBBHII', self.raw, self.entry_at + e * 20)

    def get(self, path):
        p = self.paths.get(path.lower())
        if p is None:
            return None
        _, _, _, _, _, at, size = self.entry(self.files[p])
        return self.raw[self.data_at + at:self.data_at + at + size]

    def items(self):
        return [(p, self.get(p)) for p in self.files]

    def replaced(self, new):
        """The archive with new[path] as those members' data."""
        by_entry = {self.files[self.paths[p.lower()]]: d for p, d in new.items()}
        order = sorted(self.files.values(), key=lambda e: self.entry(e)[5])
        raw = bytearray(self.raw[:self.data_at])
        blob = bytearray()
        mram = aram = 0
        for e in order:
            eid, h, attr, pad, noff, at, size = self.entry(e)
            data = by_entry.get(e)
            if data is None:
                data = self.raw[self.data_at + at:self.data_at + at + size]
            off = len(blob)
            blob += data
            blob += bytes(-len(blob) % 32)
            struct.pack_into('>HHBBHII', raw, self.entry_at + e * 20, eid, h, attr, pad, noff, off, len(data))
            if attr & 0x10:
                mram += len(blob) - off
            elif attr & 0x20:
                aram += len(blob) - off
        struct.pack_into('>I', raw, 0x04, len(raw) + len(blob))
        struct.pack_into('>I', raw, 0x10, len(blob))
        old_m, old_a = be32(self.raw, 0x14), be32(self.raw, 0x18)
        if old_m + old_a == be32(self.raw, 0x10):  # the disc's archives count preloads this way
            struct.pack_into('>II', raw, 0x14, mram, aram)
        return bytes(raw + blob)


def archive(data):
    kind, raw = unpack(data)
    return kind, Rarc(raw)


# ---------------------------------------------------------------------------------------------------------------
# Menu pictures (BTI). The European English menus hold the American English text in wider pictures, placed for
# their own layouts (right-aligned, centred or left-aligned, per picture). The translation's pictures have the
# American size (and its own format, RGB5A3). Each one goes into a transparent picture of the European size, moved
# by as much as the European English text is moved from the American one, so it sits where the layout shows text.

def bti_info(b):
    fmt = b[0]
    w, h = struct.unpack_from('>HH', b, 2)
    return fmt, w, h, be32(b, 0x1C), b[0x18]


TILES = {0: (8, 8, 4), 1: (8, 4, 8), 2: (8, 4, 8), 3: (4, 4, 16), 4: (4, 4, 16), 5: (4, 4, 16), 6: (4, 4, 32)}


def bti_alpha(b):
    """Alpha (0..15) of each pixel, or None for a format not handled here."""
    fmt, w, h, off, _ = bti_info(b)
    if fmt not in TILES:
        return None
    bw, bh, bpp = TILES[fmt]
    d = b[off:]
    a = [[0] * w for _ in range(h)]
    pos = 0
    for ty in range(0, h, bh):
        for tx in range(0, w, bw):
            if fmt == 6:  # RGBA8: AR plane then GB plane per 4x4 tile
                for k in range(16):
                    y, x = ty + k // 4, tx + k % 4
                    if y < h and x < w:
                        a[y][x] = d[pos + 2 * k] >> 4
                pos += 64
                continue
            for y in range(ty, ty + bh):
                for x in range(tx, tx + bw):
                    if fmt == 0:  # I4: pos counts 4-bit pixels
                        v = d[pos >> 1]
                        val = v >> 4 if pos % 2 == 0 else v & 15
                        pos += 1
                    elif bpp == 8:  # I8 (intensity), IA4 (alpha in the high nibble): pos counts bytes
                        val = d[pos] >> 4
                        pos += 1
                    else:  # IA8, RGB565, RGB5A3: pos counts bytes
                        v = struct.unpack_from('>H', d, pos)[0]
                        pos += 2
                        if fmt == 3:
                            val = v >> 12
                        elif fmt == 4:
                            val = 15
                        else:
                            val = 15 if v & 0x8000 else ((v >> 12) & 7) * 2
                    if y < h and x < w:
                        a[y][x] = val
    return a


def text_box(alpha):
    xs = [x for row in alpha for x, v in enumerate(row) if v > 2]
    ys = [y for y, row in enumerate(alpha) if any(v > 2 for v in row)]
    return (min(xs), min(ys)) if xs else None


def rgb5a3_pixels(b):
    fmt, w, h, off, _ = bti_info(b)
    px = [[0] * w for _ in range(h)]
    pos = off
    for ty in range(0, h, 4):
        for tx in range(0, w, 4):
            for y in range(ty, ty + 4):
                for x in range(tx, tx + 4):
                    v = struct.unpack_from('>H', b, pos)[0]
                    pos += 2
                    if y < h and x < w:
                        px[y][x] = v
    return px


def rgb5a3_bti(header, px, w, h):
    data = bytearray()
    for ty in range(0, h, 4):
        for tx in range(0, w, 4):
            for y in range(ty, ty + 4):
                for x in range(tx, tx + 4):
                    data += struct.pack('>H', px[y][x] if y < h and x < w else 0)
    head = bytearray(header[:0x20])
    struct.pack_into('>HH', head, 2, w, h)
    head[0x18] = 1
    struct.pack_into('>I', head, 0x1C, 0x20)
    return bytes(head) + bytes(data)


def fit_picture(us_pic, br_pic, pal_pic):
    """The translated picture at the European picture's size and text position; None to use it as it is."""
    ufmt, uw, uh, _, _ = bti_info(us_pic)
    bfmt, bw, bh, _, bmip = bti_info(br_pic)
    pfmt, pw, ph, _, _ = bti_info(pal_pic)
    if (bw, bh) == (pw, ph) or bfmt != 5 or bmip > 1 or (uw, uh) != (bw, bh):
        return None
    ua, pa = bti_alpha(us_pic), bti_alpha(pal_pic)
    ub, pb = (text_box(ua) if ua else None), (text_box(pa) if pa else None)
    if ub and pb:
        dx, dy = pb[0] - ub[0], pb[1] - ub[1]
    else:
        dx, dy = (pw - bw) // 2, (ph - bh) // 2
    dx = max(0, min(dx, pw - bw))
    dy = max(0, min(dy, ph - bh))
    src = rgb5a3_pixels(br_pic)
    px = [[0] * pw for _ in range(ph)]
    for y in range(min(bh, ph)):
        for x in range(min(bw, pw)):
            px[y + dy][x + dx] = src[y][x]
    return rgb5a3_bti(br_pic, px, pw, ph)


# ---------------------------------------------------------------------------------------------------------------
# The translation, file by file

def changed_members(us_arc, br_arc):
    out = {}
    for p, d in br_arc.items():
        if us_arc.get(p) != d:
            out[p] = d
    return out


class Pack:
    def __init__(self, us, br, pal, out):
        self.us, self.br, self.pal, self.out = us, br, pal, out
        self.files = {}  # PAL path -> new bytes
        self.notes = []
        self.members = 0

    def rebuild(self, pal_path, replace):
        """The European archive pal_path with members replaced ({member: data}), re-compressed as on the disc."""
        kind, arc = archive(self.pal.read(pal_path))
        if not replace:
            return
        raw = arc.replaced(replace)
        check = Rarc(raw)
        for p, d in arc.items():
            want = replace.get(p, d)
            if check.get(p) != want:
                raise SystemExit('lm_language: internal error rebuilding %s (%s)' % (pal_path, p))
        self.files[pal_path] = pack(kind, raw)
        self.members += len(replace)

    def events(self):
        for path in self.br.names():
            if not path.startswith('/Event/') or not path.endswith('.szp'):
                continue
            b, u = self.br.read(path), self.us.read(path)
            if b == u:
                continue
            _, br_arc = archive(b)
            _, us_arc = archive(u)
            _, pal_arc = archive(self.pal.read(path))
            english = [p for p in pal_arc.files if p.lower().startswith('/message/english/')]
            replace = {}
            for m, data in changed_members(us_arc, br_arc).items():
                orig = us_arc.get(m)
                target = None
                if m.lower().startswith('/message/'):
                    same = '/message/english/' + m.rsplit('/', 1)[1]
                    if pal_arc.get(same) is not None and pal_arc.get(same) == orig:
                        target = same
                    else:
                        equal = [p for p in english if pal_arc.get(p) == orig]
                        if len(equal) == 1:
                            target = equal[0]
                        elif len(english) == 1:
                            target = english[0]  # the European English text differs a little; the script is the same
                            self.notes.append('%s: %s replaces %s (European English differs slightly)' % (path, m, target))
                elif pal_arc.get(m) == orig:
                    target = m
                if target is None:
                    raise SystemExit('lm_language: no European place for %s %s' % (path, m))
                replace[pal_arc.paths[target.lower()]] = data
            self.rebuild(path, replace)

    def archive_by_content(self, us_path, br_path, pal_path):
        """Members changed in a US archive go where the European archive holds the same US data."""
        _, us_arc = archive(self.us.read(us_path))
        _, br_arc = archive(self.br.read(br_path))
        _, pal_arc = archive(self.pal.read(pal_path))
        by_hash = {}
        for p, d in pal_arc.items():
            by_hash.setdefault(sha1(d), []).append(p)
        replace = {}
        for m, data in changed_members(us_arc, br_arc).items():
            if pal_arc.get(m) == us_arc.get(m):
                replace[pal_arc.paths[m.lower()]] = data
                continue
            places = by_hash.get(sha1(us_arc.get(m)), [])
            if not places:
                raise SystemExit('lm_language: no European place for %s %s' % (us_path, m))
            for p in places:
                replace[p] = data
        self.rebuild(pal_path, replace)

    def menu_archive(self, us_path, pal_path):
        """A menu archive: the American Kawano\\ENGLISH one's translated pictures into the European Kawano\\e one,
        where the European English picture is called pal_<name> (or the same name, or holds the same data), fitted to
        the European picture's size."""
        _, us_arc = archive(self.us.read(us_path))
        _, br_arc = archive(self.br.read(us_path))
        _, pal_arc = archive(self.pal.read(pal_path))
        by_hash = {}
        for p, d in pal_arc.items():
            by_hash.setdefault(sha1(d), []).append(p)
        replace = {}
        fitted = 0
        for m, data in changed_members(us_arc, br_arc).items():
            orig = us_arc.get(m)
            folder, name = m.rsplit('/', 1)
            cands = [m, folder + '/pal_' + name[2:]] if name.startswith('e_') else [m, folder + '/pal_' + name]
            target = next((pal_arc.paths[c.lower()] for c in cands if c.lower() in pal_arc.paths), None)
            if target is None:
                same = by_hash.get(sha1(orig), [])
                target = same[0] if same else None
            if target is None:
                self.notes.append('%s %s: no European picture (the European menu has no such message)' % (us_path, m))
                continue
            new = data
            if m.endswith('.bti'):
                fit = fit_picture(orig, data, pal_arc.get(target))
                if fit is not None:
                    new = fit
                    fitted += 1
            replace[target] = new
        self.rebuild(pal_path, replace)
        if fitted:
            self.notes.append('%s: %d pictures fitted to the European size' % (pal_path, fitted))

    def loose_into_archive(self, us_dir, pal_path):
        """Loose US files (the ending's pictures) go into the European archive member with the same US data."""
        _, pal_arc = archive(self.pal.read(pal_path))
        by_hash = {}
        for p, d in pal_arc.items():
            by_hash.setdefault(sha1(d), []).append(p)
        replace = {}
        for path in self.br.names():
            if not path.startswith(us_dir + '/'):
                continue
            b, u = self.br.read(path), self.us.read(path)
            if b == u:
                continue
            places = by_hash.get(sha1(u), [])
            if not places:
                raise SystemExit('lm_language: no European place for %s' % path)
            for p in places:
                replace[p] = b
        self.rebuild(pal_path, replace)

    def dol(self):
        """The texts the translation changed in main.dol: each US string, found in the European main.dol."""
        us, br, pal = self.us.dol(), self.br.dol(), self.pal.dol()
        if len(us) != len(br):
            raise SystemExit('lm_language: the translation changed the size of main.dol')
        diff = [i for i in range(len(us)) if us[i] != br[i]]

        def text(b):  # the characters of the game's menu strings (a pointer table may sit right before one)
            return b == 0x0A or 0x20 <= b <= 0x7E

        runs = []
        for i in diff:
            s = i
            while s > 0 and text(us[s - 1]) and text(br[s - 1]):
                s -= 1
            e = i
            while e < len(us) and (us[e] != 0 or br[e] != 0) and (text(us[e]) or us[e] == 0) and (text(br[e]) or br[e] == 0):
                e += 1
            if not runs or s > runs[-1][1]:
                runs.append([s, e])
            else:
                runs[-1][1] = max(runs[-1][1], e)
        offs = struct.unpack_from('>18I', pal, 0)
        addrs = struct.unpack_from('>18I', pal, 72)
        sizes = struct.unpack_from('>18I', pal, 144)

        def addr_of(o):
            for k in range(18):
                if sizes[k] and offs[k] <= o < offs[k] + sizes[k]:
                    return addrs[k] + o - offs[k]
            return None

        patches = []
        seen = set()
        for s, e in runs:
            old, new = us[s:e], br[s:e]
            if old == new:
                continue
            at = pal.find(old)
            found = 0
            while at >= 0:
                a = addr_of(at)
                if a is not None:
                    found += 1
                    if a not in seen:  # the US disc holds some of these texts twice
                        seen.add(a)
                        patches.append((a, old, new))
                at = pal.find(old, at + 1)
            if not found:
                self.notes.append('main.dol text not found in the European DOL: %r' % old[:40])
        return patches

    def write(self, patches):
        root = os.path.join(self.out, 'lang', 'pt')
        files = os.path.join(root, 'files')
        index = []
        for p, data in sorted(self.files.items()):
            dst = os.path.join(files, *p.strip('/').split('/'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(data)
            index.append('%d %s' % (len(data), p.strip('/')))
        open(os.path.join(root, 'pack.txt'), 'w', newline='\n').write(
            '# LM360 language pack: <size> <path under files>. Made by Tools/lm_language.py; never share it.\n'
            + '\n'.join(index) + '\n')
        lines = ['# <address> <original bytes> <new bytes>: texts of main.dol, patched only where the original is found']
        for a, old, new in patches:
            lines.append('%08X %s %s' % (a, old.hex(), new.hex()))
        open(os.path.join(root, 'dol.txt'), 'w', newline='\n').write('\n'.join(lines) + '\n')
        return root, len(index)


def selftest(pal_dir):
    """Every RARC of the European disc rebuilt with no change is the same bytes; Yaz0/Yay0 round trips."""
    pal = Disc(pal_dir)
    count = 0
    for p in pal.names():
        kind, raw = unpack(pal.read(p))
        if raw[:4] != b'RARC':
            continue
        arc = Rarc(raw)
        if arc.replaced({p2: d for p2, d in arc.items()}) != raw:
            raise SystemExit('selftest: %s rebuilt differently' % p)
        count += 1
    for sample in (b'', b'a', b'abcabcabcabcabcabc' * 50, os.urandom(5000), bytes(70000)):
        for kind in ('Yaz0', 'Yay0'):
            pack(kind, sample)
    print('selftest: %d archives rebuilt byte for byte; Yaz0/Yay0 round trips' % count)


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == '--selftest':
        selftest(sys.argv[2] if len(sys.argv) > 2 else os.path.join('GameData', 'GLMP01_rev0'))
        return
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('usa')
    ap.add_argument('ptbr')
    ap.add_argument('--pal', default=os.path.join('GameData', 'GLMP01_rev0'))
    ap.add_argument('--out', default=os.path.join('Builds', 'lang'))
    a = ap.parse_args()
    us, br, pal = Disc(a.usa), Disc(a.ptbr), Disc(a.pal)
    if us.id != US_ID:
        raise SystemExit('lm_language: %s is %s, not the North American disc (GLME01)' % (a.usa, us.id))
    if br.id != US_ID:
        raise SystemExit('lm_language: %s is %s; the PT-BR translation is built on GLME01' % (a.ptbr, br.id))
    if pal.id != PAL_ID:
        raise SystemExit('lm_language: %s is %s, not the European disc (GLMP01)' % (a.pal, pal.id))
    if us.dol() == br.dol() and all(us.read(p) == br.read(p) for p in ('/Game/game_usa.szp',)):
        raise SystemExit('lm_language: %s looks like the untranslated disc' % a.ptbr)
    pk = Pack(us, br, pal, a.out)
    print('events...')
    pk.events()
    print('game_e.szp...')
    pk.archive_by_content('/Game/game_usa.szp', '/Game/game_usa.szp', '/Game/game_e.szp')
    print('menus...')
    # The European game reads its English menus from Kawano\e (Kawano\ENGLISH is the American copy, unused there).
    for n in ('res_acnt', 'res_cont', 'res_slct', 'res_save', 'res_hisc'):
        p = '/Kawano/ENGLISH/%s.szp' % n
        if us.read(p) is not None and br.read(p) != us.read(p) and pal.read('/Kawano/e/%s.szp' % n) is not None:
            pk.menu_archive(p, '/Kawano/e/%s.szp' % n)
    print('ending...')
    pk.loose_into_archive('/Ending/English', '/Ending/english.szp')
    patches = pk.dol()
    root, n = pk.write(patches)
    others = [p for p in br.names() if br.read(p) != us.read(p) and not (
        p.startswith('/Event/') or p.startswith('/Kawano/ENGLISH/') or p.startswith('/Ending/English/')
        or p == '/Game/game_usa.szp')]
    print('pack: %d files, %d members replaced, %d main.dol texts -> %s' % (n, pk.members, len(patches), root))
    for note in pk.notes:
        print('  note:', note)
    if others:
        print('  not used (not needed by the port):', ', '.join(others))


if __name__ == '__main__':
    main()
