# -*- coding: utf-8 -*-
"""Mesin tulisan tangan: font tulisan + gambar kertas -> halaman PNG.

Pakai:
    import engine
    engine.setup("background/kertas-polos-a4.png", "template-tulisan/tulisan-hanung.ttf")
    flow = engine.Flow()
    flow.ident("Nama : ...")
    flow.para("Isi paragraf ...", indent=True)
    flow.pages  # list PIL.Image
"""
import os
import random
import statistics
import unicodedata

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

PAGE_W = 1056          # semua kertas diskalakan ke lebar ini
LEFT0 = 60
BASE = 3               # jarak baseline ke garis (diatur setup() dari tebal garis)
INK = (22, 22, 24)
DEEP = set("fgjG")     # huruf berekor ke bawah: ukurannya dibatasi

# diisi setup()
PAPER_IMG = None
LINES = []
GEND = 1000
SIZE = ISZ = HSZ = IND = 22
FMILIK = None
VARIANTS = {}
HAVE = set()
_FONTS = {}
rnd = random.Random(20261007)


def build_variants(src):
    """Font turunan: varian tiap huruf (.alt1, .alt2, ...) dipetakan ke
    codepoint PUA supaya bentuk tiap huruf bisa dipilih acak."""
    fnt = TTFont(src)
    cmap = fnt.getBestCmap()
    order = set(fnt.getGlyphOrder())
    variants = {}
    pua = 0xE000
    for cp in sorted(cmap):
        ch = chr(cp)
        if not ch.isalnum():
            continue
        g = cmap[cp]
        cps = [cp]
        for suf in (".alt1", ".alt2", ".alt3", ".alt4"):
            gn = g + suf
            if gn in order:
                while pua in cmap:
                    pua += 1
                for t in fnt["cmap"].tables:
                    if t.isUnicode():
                        t.cmap[pua] = gn
                cps.append(pua)
                pua += 1
        variants[ch] = cps
    out = os.path.splitext(src)[0] + "_var.ttf"
    # tulis ulang hanya kalau belum ada/usang (file yg sedang dipakai terkunci di Windows)
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        fnt.save(out)
    return out, variants


def detect_lines(img):
    """Cari garis horizontal kertas. Return (lines, spasi, tebal) atau
    (None, None, None) kalau kertasnya polos."""
    W, H = img.size
    band = img.convert("L").crop((int(W * 0.25), 0, int(W * 0.75), H))
    col = list(band.resize((1, H), Image.BOX).getdata())
    med = statistics.median(col)
    dark = [v < med - 15 for v in col]
    bands, y = [], 0
    while y < H:
        if dark[y]:
            y0 = y
            while y < H and dark[y]:
                y += 1
            bands.append(((y0 + y - 1) / 2, y - y0))
        y += 1
    if len(bands) < 12:
        return None, None, None
    centers = [c for c, _ in bands]
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    g0 = statistics.median(gaps)
    if not 20 <= g0 <= 70:
        return None, None, None
    # ambil deretan garis terpanjang yang jaraknya teratur
    best, cur = [], [bands[0]]
    for a, b in zip(bands, bands[1:]):
        if abs((b[0] - a[0]) - g0) <= g0 * 0.2:
            cur.append(b)
        else:
            best = max(best, cur, key=len)
            cur = [b]
    best = max(best, cur, key=len)
    if len(best) < 12:
        return None, None, None
    thick = statistics.median(t for _, t in best)
    return [int(round(c)) for c, _ in best], g0, thick


def top_ink(img, y_stop):
    """Baris tergelap di area atas kertas (mis. border). None kalau kosong."""
    if y_stop <= 0:
        return None
    W = img.size[0]
    band = img.convert("L").crop((int(W * 0.25), 0, int(W * 0.75), y_stop))
    col = list(band.resize((1, y_stop), Image.BOX).getdata())
    med = statistics.median(col)
    ys = [y for y, v in enumerate(col) if v < med - 15]
    return max(ys) if ys else None


def setup(paper_path, font_path, seed=20261007):
    global PAPER_IMG, LINES, GEND, SIZE, ISZ, HSZ, IND, BASE, FMILIK, VARIANTS, HAVE, _FONTS, rnd
    rnd = random.Random(seed)
    img = Image.open(paper_path).convert("RGB")
    if img.width != PAGE_W:
        img = img.resize((PAGE_W, round(img.height * PAGE_W / img.width)), Image.LANCZOS)
    PAPER_IMG = img
    W, H = img.size

    lines, gap, thick = detect_lines(img)
    if lines:
        LINES = lines
        # ujung kanan garis (median), teks tidak boleh lewat ini
        g = img.convert("L").load()
        ends = []
        for yl in LINES:
            xs = [x for x in range(int(W * 0.66), W)
                  if any(g[x, yy] < 190 for yy in range(max(0, yl - 2), min(H, yl + 3)))]
            if xs:
                ends.append(max(xs))
        GEND = int(statistics.median(ends)) if ends else W - 56
        GEND = max(int(W * 0.8), min(GEND, W - 8))
    else:
        gap = 34
        LINES = list(range(int(H * 0.072), int(H * 0.97), gap))
        GEND = W - 56

    SIZE = max(14, round(22 * gap / 34.5))
    K = SIZE / 54.0
    HSZ, ISZ, IND = int(58 * K), int(56 * K), int(115 * K)
    # baseline harus di atas tebal garis, bukan nempel (font bisa turun sedikit di bawah baseline)
    BASE = max(3, int(thick // 2 + 3)) if thick else 3
    # border atas kertas bisa mepet garis tulis pertama -> huruf tinggi bakal nabrak, buang garis itu
    drop = int(thick or 0) + 2
    need = min(ISZ * 1.15 + BASE, gap - (thick or 0) - 2)
    head = top_ink(img, LINES[0] - drop)
    while head is not None and LINES[0] - head < need:
        LINES.pop(0)
        head = top_ink(img, LINES[0] - drop)

    FMILIK, VARIANTS = build_variants(font_path)
    HAVE = set(TTFont(FMILIK).getBestCmap().keys())
    _FONTS = {}


# ---------- teks ----------
_MAP = {"&": " dan ", "@": " at ", "#": "", "—": "-", "–": "-",
        "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...",
        "•": "-", "\t": " ", "\n": " ", " ": " "}


def clean(text):
    """Buang/ganti karakter yang tidak ada di font tulisan."""
    out = []
    for ch in text:
        ch = _MAP.get(ch, ch)
        for c in ch:
            if c == " " or ord(c) in HAVE:
                out.append(c)
                continue
            base = unicodedata.normalize("NFKD", c)[0]  # e.g. é -> e
            if ord(base) in HAVE:
                out.append(base)
    return " ".join("".join(out).split())


# ---------- gambar huruf ----------
def font_of(size):
    f = _FONTS.get(size)
    if f is None:
        f = _FONTS[size] = ImageFont.truetype(FMILIK, size)
    return f


def choose_cp(ch):
    cps = VARIANTS.get(ch)
    if not cps:
        return ord(ch)
    if len(cps) == 1:
        return cps[0]
    w = [0.30] + [0.70 / (len(cps) - 1)] * (len(cps) - 1)
    return rnd.choices(cps, weights=w, k=1)[0]


def new_page():
    return PAPER_IMG.copy()


def ink():
    return (INK[0] + rnd.randint(-8, 8), INK[1] + rnd.randint(-8, 8),
            INK[2] + rnd.randint(-6, 10))


def draw_char(paper, x, base_y, cp, size, steady=False, ax=0.0):
    ch = chr(cp)
    font = font_of(size)
    w = int(font.getlength(ch)) + 30
    tmp = Image.new("RGBA", (w, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    c = ink() + (255,)
    d.text((15, 78), ch, font=font, fill=c, anchor="ls", stroke_width=1, stroke_fill=c)
    ang = rnd.uniform(-0.5, 0.5) if steady else rnd.uniform(-0.8, 0.8)
    if ch in ".,:;":
        ang = rnd.uniform(-0.7, 0.7)
    tmp = tmp.rotate(ang, expand=True, resample=Image.BICUBIC)
    jx, jy = (0.3, 0.3) if steady else (0.5, 0.5)
    paper.paste(tmp, (int(x - 15 + rnd.uniform(-jx, jx)),
                      int(base_y - 78 + rnd.uniform(-jy, jy))), tmp)
    return font.getlength(ch) + ax


def pick_size(ch, size):
    if ch in DEEP:
        return size + rnd.choice([-3, -2, -1, -1, 0])
    s = size + rnd.choices([-1, 0, 0, 0, 1], k=1)[0]
    if ch.isupper() or ch.isdigit():
        s += rnd.choice([0, 0, 1])
    return s


def build_toks(ln, size):
    """Token per huruf/spasi: ('c', ch, cp, sz, ax) atau ('s', spj)."""
    toks = []
    for ch in ln:
        if ch == " ":
            toks.append(("s", rnd.uniform(0, 1.5)))
        else:
            ax = rnd.uniform(-0.3, 0.8)
            if ch in ".,:;'!":
                ax *= 0.9
            toks.append(("c", ch, choose_cp(ch), pick_size(ch, size), ax))
    return toks


def toks_width(toks, size):
    spb = font_of(size).getlength(" ")
    tot = 0.0
    for t in toks:
        if t[0] == "s":
            tot += spb + t[1]
        else:
            tot += font_of(t[3]).getlength(chr(t[2])) + t[4]
    return tot


def put_line(paper, y_line, ln, x_left, slope, size=None, base=None,
             steady=False, target=None, prebuilt=None):
    size = size or SIZE
    base = BASE if base is None else base
    toks = prebuilt if prebuilt is not None else build_toks(ln, size)
    spb = font_of(size).getlength(" ")
    nsp = sum(1 for t in toks if t[0] == "s")
    sp_extra = 0.0
    if target and nsp > 0:
        sp_extra = max(-2.0, min((target - toks_width(toks, size)) / nsp, 5.0))
    x = x_left
    for t in toks:
        if t[0] == "s":
            x += spb + t[1] + sp_extra
            continue
        base_y = (y_line - base) + slope * (x - x_left)
        x += draw_char(paper, x, base_y, t[2], t[3], steady=steady, ax=t[4])


def text_width(ln, size):
    return sum(font_of(size).getlength(c) for c in ln)


def wrap_ident(text):
    """Pecah baris identitas yang kepanjangan jadi beberapa baris."""
    max_w = GEND - 30 - LEFT0
    out, cur = [], ""
    for wd in text.split(" "):
        cand = (cur + " " + wd).strip()
        if cur and text_width(cand, ISZ) > max_w:
            out.append(cur)
            cur = wd
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


def chars_per_line():
    sample = "pembekalan kuliah kerja nyata membantu warga desa membaca potensi "
    return (GEND - 20 - LEFT0) / (text_width(sample, SIZE) / len(sample))


class Flow:
    def __init__(self):
        self.pages = [new_page()]
        self.row = 0
        self.page_no = 0

    @property
    def paper(self):
        return self.pages[self.page_no]

    def y(self):
        return LINES[self.row]

    def need(self, n):
        return self.row + n - 1 < len(LINES)

    def newpage(self):
        self.pages.append(new_page())
        self.page_no += 1
        self.row = 0

    def blank(self, n=1):
        for _ in range(n):
            if not self.need(1):
                self.newpage()
            self.row += 1

    def ident(self, txt):
        for ln in wrap_ident(clean(txt)):
            if not self.need(1):
                self.newpage()
            put_line(self.paper, self.y(), ln, LEFT0 + rnd.uniform(-3, 3), 0.0,
                     size=ISZ, steady=True)
            self.row += 1

    def para(self, txt, indent=False):
        txt = clean(txt)
        if not txt:
            return
        captured = [build_toks(w, SIZE) for w in txt.split(" ")]
        spb = font_of(SIZE).getlength(" ")

        def words_width(idxs):
            return sum(toks_width(captured[k], SIZE) for k in idxs) + spb * max(0, len(idxs) - 1)

        xl = LEFT0 + rnd.uniform(-3, 4)
        base_lim = (GEND - 20) - xl
        lines, cur, cw, i, first = [], [], 0.0, 0, True
        while i < len(captured):
            lim = base_lim - (IND if (first and indent) else 0)
            wk = toks_width(captured[i], SIZE)
            add = wk if not cur else spb + wk
            if cur and cw + add > lim:
                lines.append(cur)
                cur, cw, first = [], 0.0, False
                continue
            cw += add
            cur.append(i)
            i += 1
        if cur:
            lines.append(cur)
        # rapikan ekor yatim: baris non-terakhir >=85%, terakhir boleh pendek
        guard = 0
        while len(lines) > 1 and words_width(lines[-1]) < 0.70 * base_lim and guard < 6:
            guard += 1
            prev = lines[-2]
            if len(prev) < 2:
                break
            cand_prev, cand_last = prev[:-1], [prev[-1]] + lines[-1]
            if words_width(cand_prev) < 0.85 * base_lim or words_width(cand_last) > base_lim + 30:
                break
            lines[-2], lines[-1] = cand_prev, cand_last
        first = True
        for idxs in lines:
            if not self.need(1):
                self.newpage()
            x_start = xl + (IND if (first and indent) else 0)
            target = (GEND - rnd.uniform(8, 18)) - x_start
            toks = []
            for j, k in enumerate(idxs):
                if j:
                    toks.append(("s", rnd.uniform(0, 1.5)))
                toks.extend(captured[k])
            put_line(self.paper, self.y(), "", x_start, rnd.uniform(-0.001, 0.001),
                     target=target, prebuilt=toks)
            self.row += 1
            first = False

    def fill(self):
        """Jumlah halaman terpakai (pecahan), mis. 1.0 = pas satu halaman."""
        return self.page_no + self.row / len(LINES)
