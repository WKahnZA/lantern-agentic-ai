r"""make_qr.py - the in-person door: one QR code per demonstration object, pointing at the visitor guide with the object pre-filled.

    python data\make_qr.py                      (the demo objects below -> eval\qr\<ref>.png + a contact sheet)
    python data\make_qr.py MNAR-2026.10.2 M1111160005414
    python data\make_qr.py --page https://... --out eval\qr

Uses the qrcode package when it is installed (pip install qrcode); otherwise a built-in encoder (byte mode, error correction M,
versions 1-7, up to 122 bytes) so nothing needs installing. First run: scan one code with a phone - if it does not read, install the package. Each PNG is 10 modules/pixel with a quiet zone, plus a label line under the code (the object's reference) so the
printed label can be checked against the record. The contact sheet (qr-contact-sheet.png) holds every code with its title,
ready to print and cut for the demonstration labels.
"""
import argparse, os, sys
from PIL import Image, ImageDraw, ImageFont

PAGE = os.environ.get("VISITOR_PAGE", "https://ca-visitor-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
DEMO = [("MNAR-2026.10.2", "Lion au serpent"), ("M1111160005414", "Cinq apôtres : Saint Thomas"), ("MNAR-2026.10.05-4", "Le Radeau de la Méduse"),
        ("MNAR-2026.10.1", "Statue of a dog (test object)")]

# ----------------------------------------------------------------------------- a small QR encoder (byte mode, ECC M, v1-10)
_EC_M = {1: (1, 16, 10), 2: (1, 28, 16), 3: (1, 44, 26), 4: (2, 32, 18), 5: (2, 43, 24), 6: (4, 27, 16), 7: (4, 31, 18)}
# (blocks, data codewords per block, ec codewords per block) - versions 1-7 at ECC M have equal-sized blocks; up to 122 bytes of URL
_EXP = [0] * 512; _LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x; _LOG[_x] = _i; _x <<= 1
    if _x & 0x100: _x ^= 0x11D
for _i in range(255, 512): _EXP[_i] = _EXP[_i - 255]


def _rs(data: list[int], n_ec: int) -> list[int]:
    gen = [1]
    for i in range(n_ec):
        gen = [a ^ (_EXP[_LOG[b] + i] if b else 0) for a, b in zip(gen + [0], [0] + gen)]
    res = [0] * n_ec
    for d in data:
        f = d ^ res[0]; res = res[1:] + [0]
        if f:
            for j in range(n_ec): res[j] ^= _EXP[_LOG[gen[j + 1]] + _LOG[f]]
    return res


def _capacity(v: int) -> int:
    b, dc, _ = _EC_M[v]; return b * dc


def _version_for(nbytes: int) -> int:
    for v in range(1, 8):
        cap = _capacity(v) - 2                         # mode (4 bits) + 8-bit length = 2 codewords
        if nbytes <= cap: return v
    raise ValueError(f"the address is {nbytes} bytes; this encoder stops at 122 (version 7) - use a shorter page address (a custom domain) or install the qrcode package")


def _bits(text: bytes, v: int) -> list[int]:
    cap = _capacity(v) * 8
    out = [0, 1, 0, 0]                                 # byte mode
    nlen = 8
    out += [int(c) for c in format(len(text), f"0{nlen}b")]
    for b in text: out += [int(c) for c in format(b, "08b")]
    out += [0] * min(4, cap - len(out))
    while len(out) % 8: out.append(0)
    pads = [0xEC, 0x11]; i = 0
    while len(out) < cap:
        out += [int(c) for c in format(pads[i % 2], "08b")]; i += 1
    return out


def _codewords(text: bytes, v: int) -> list[int]:
    bits = _bits(text, v); data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    b, dc, ec = _EC_M[v]
    blocks = [data[i * dc:(i + 1) * dc] for i in range(b)]
    ecs = [_rs(bl, ec) for bl in blocks]
    out = []
    for i in range(dc): out += [bl[i] for bl in blocks]
    for i in range(ec): out += [e[i] for e in ecs]
    return out


_ALIGN = {2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}


def _matrix(text: str) -> list[list[int]]:
    data = text.encode("utf-8"); v = _version_for(len(data)); n = 17 + 4 * v
    m = [[None] * n for _ in range(n)]
    def setf(r, c, val):
        if 0 <= r < n and 0 <= c < n: m[r][c] = val
    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                inside = 0 <= r <= 6 and 0 <= c <= 6
                dark = inside and (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4))
                setf(r0 + r, c0 + c, 1 if dark else 0)
    finder(0, 0); finder(0, n - 7); finder(n - 7, 0)
    for i in range(8, n - 8): m[6][i] = m[i][6] = 1 if i % 2 == 0 else 0
    if v >= 2:
        pos = _ALIGN[v]
        for r in pos:
            for c in pos:
                if m[r][c] is None:
                    for dr in range(-2, 3):
                        for dc in range(-2, 3):
                            setf(r + dr, c + dc, 1 if max(abs(dr), abs(dc)) != 1 else 0)
    m[n - 8][8] = 1                                      # dark module
    for i in range(9): 
        if m[8][i] is None: m[8][i] = 0
        if m[i][8] is None: m[i][8] = 0
    for i in range(8):
        if m[8][n - 1 - i] is None: m[8][n - 1 - i] = 0
        if m[n - 1 - i][8] is None: m[n - 1 - i][8] = 0
    if v >= 7:
        for r in range(6):
            for c in range(3): m[r][n - 11 + c] = 0; m[n - 11 + c][r] = 0
    cw = _codewords(data, v); bits = [int(b) for c in cw for b in format(c, "08b")]
    bi = 0; col = n - 1; up = True
    while col > 0:
        if col == 6: col -= 1
        rows = range(n - 1, -1, -1) if up else range(n)
        for r in rows:
            for c in (col, col - 1):
                if m[r][c] is None:
                    bit = bits[bi] if bi < len(bits) else 0; bi += 1
                    m[r][c] = bit ^ ((r + c) % 2 == 0)   # mask 0
        col -= 2; up = not up
    # format info for ECC M, mask 0
    fmt = 0b101010000010010
    fbits = [int(b) for b in format(fmt, "015b")]
    for i in range(6): m[8][i] = fbits[i]
    m[8][7] = fbits[6]; m[8][8] = fbits[7]; m[7][8] = fbits[8]
    for i in range(9, 15): m[14 - i][8] = fbits[i]
    for i in range(7): m[n - 1 - i][8] = fbits[i]            # bits 14..8, rows n-1..n-7 (row n-8 stays the dark module)
    for i in range(7, 15): m[8][n - 15 + i] = fbits[i]       # bits 7..0, columns n-8..n-1
    if v >= 7:
        vi = {7: 0x07C94, 8: 0x085BC, 9: 0x09A99, 10: 0x0A4D3}[v]
        vb = [int(b) for b in format(vi, "018b")][::-1]
        for i in range(18):
            m[i // 3][n - 11 + i % 3] = vb[i]; m[n - 11 + i % 3][i // 3] = vb[i]
    return [[1 if x else 0 for x in row] for row in m]


def matrix(text: str) -> list[list[int]]:
    """The qrcode package when installed (pip install qrcode) - a scanner-tested encoder; else the built-in one above."""
    try:
        import qrcode
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0); q.add_data(text); q.make(fit=True)
        return [[1 if x else 0 for x in row] for row in q.get_matrix()]
    except ImportError:
        return _matrix(text)


def render(text: str, label: str, scale: int = 10, quiet: int = 4) -> Image.Image:
    m = matrix(text); n = len(m); size = (n + 2 * quiet) * scale
    img = Image.new("RGB", (size, size + 70), "white"); d = ImageDraw.Draw(img)
    for r in range(n):
        for c in range(n):
            if m[r][c]: d.rectangle([(c + quiet) * scale, (r + quiet) * scale, (c + quiet + 1) * scale - 1, (r + quiet + 1) * scale - 1], fill="black")
    try: f = ImageFont.truetype("DejaVuSans.ttf", 22)
    except Exception: f = ImageFont.load_default()
    w = d.textlength(label, font=f); d.text(((size - w) / 2, size + 20), label, font=f, fill="black")
    return img


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("refs", nargs="*", help="object references (default: the demonstration objects)")
    ap.add_argument("--page", default=PAGE); ap.add_argument("--out", default=os.path.join(REPO, "eval", "qr"))
    a = ap.parse_args()
    items = [(r, dict(DEMO).get(r, r)) for r in a.refs] if a.refs else DEMO
    os.makedirs(a.out, exist_ok=True)
    sheet = []
    for ref, title in items:
        url = f"{a.page.rstrip('/')}/ask?ref={ref}"
        img = render(url, ref); path = os.path.join(a.out, f"{ref.replace('/', '_')}.png"); img.save(path); sheet.append((img, ref, title, url))
        print(f"  {ref:22} {url}")
    cols = 2; w = max(i.width for i, *_ in sheet); h = max(i.height for i, *_ in sheet) + 40
    rows = -(-len(sheet) // cols); cs = Image.new("RGB", (cols * (w + 40) + 40, rows * (h + 40) + 40), "white"); d = ImageDraw.Draw(cs)
    try: f = ImageFont.truetype("DejaVuSans.ttf", 24)
    except Exception: f = ImageFont.load_default()
    for i, (img, ref, title, url) in enumerate(sheet):
        x = 40 + (i % cols) * (w + 40); y = 40 + (i // cols) * (h + 40)
        cs.paste(img, (x, y)); d.text((x, y + img.height + 6), title[:48], font=f, fill="black")
    cs.save(os.path.join(a.out, "qr-contact-sheet.png"))
    print(f"written {len(sheet)} code(s) + qr-contact-sheet.png in {a.out} - print, cut, place on the demonstration labels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
