# -*- coding: utf-8 -*-
"""AI TULIS: baca folder materi -> AI menulis resume -> jadi tulisan tangan.

Hasil: output/<nama_materi>/ berisi halaman PNG, PDF, dan teks.md.
Jalankan lewat AI-TULIS.bat (interaktif)."""
import base64
import glob
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import fitz  # PyMuPDF
from PIL import Image

import engine

CFG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AI-TULIS")
CFG_FILE = os.path.join(CFG_DIR, "config.json")   # di luar folder proyek: API key tidak ikut terbagi
DOC_EXT = (".pptx", ".pdf", ".docx", ".txt", ".md")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
DEFAULT_INSTRUKSI = ("Buat resume materi ini dengan bahasa sendiri, seperti mahasiswa "
                     "yang menulis resume tangan setelah mengikuti materi.")


# ---------------- input pengguna ----------------
def ask(label, default=""):
    tip = f" [{default}]" if default else ""
    val = input(f"{label}{tip}: ").strip().strip('"')
    return val or default


def ask_secret(label, has_saved):
    tip = " [Enter = pakai yang tersimpan]" if has_saved else ""
    if sys.stdin.isatty():
        import getpass
        return getpass.getpass(f"{label}{tip}: ").strip()
    return input(f"{label}{tip}: ").strip()


def choose(label, items, default_name=""):
    """Pilih dari daftar (nomor) atau ketik path sendiri."""
    print(f"\n{label}")
    for i, it in enumerate(items, 1):
        print(f"  {i}. {os.path.basename(it)}")
    d = ""
    for i, it in enumerate(items, 1):
        if os.path.basename(it) == default_name or it == default_name:
            d = str(i)
    val = ask("Pilih nomor (atau tempel path)", d)
    if val.isdigit() and 1 <= int(val) <= len(items):
        return items[int(val) - 1]
    return val


def load_cfg():
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg):
    os.makedirs(CFG_DIR, exist_ok=True)
    with open(CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ---------------- baca materi ----------------
def to_data_url(img, max_side=1024):
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def read_pptx(path):
    z = zipfile.ZipFile(path)
    slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                    key=lambda n: int(re.findall(r"\d+", n)[0]))
    texts, images = [], []
    for idx, n in enumerate(slides, 1):
        x = z.read(n).decode("utf8", "ignore")
        paras = re.findall(r"<a:p>.*?</a:p>", x, re.S)
        t = " // ".join(s for s in (" ".join("".join(re.findall(r"<a:t>([^<]*)</a:t>", p)).split())
                                    for p in paras) if s)
        texts.append(f"[Slide {idx}] {t}")
        # slide yang teksnya sedikit (mis. poster judul berisi nama pemateri) dikirim sebagai gambar
        if (idx <= 2 or len(t) < 40) and len(images) < 8:
            rel = n.replace("slides/", "slides/_rels/") + ".rels"
            if rel in z.namelist():
                media = re.findall(r'Target="\.\./media/([^"]+)"', z.read(rel).decode("utf8", "ignore"))
                media = [m for m in media if m.lower().endswith(IMG_EXT)]
                if media:
                    big = max(media, key=lambda m: z.getinfo("ppt/media/" + m).file_size)
                    try:
                        images.append(to_data_url(Image.open(io.BytesIO(z.read("ppt/media/" + big)))))
                    except Exception:
                        pass
    return "\n".join(texts), images


def read_pdf(path):
    d = fitz.open(path)
    texts, images = [], []
    for i, p in enumerate(d, 1):
        t = " ".join(p.get_text().split())
        texts.append(f"[Halaman {i}] {t}")
        if len(t) < 40 and len(images) < 15:   # halaman berupa gambar
            pix = p.get_pixmap(matrix=fitz.Matrix(1000 / p.rect.width, 1000 / p.rect.width))
            images.append(to_data_url(Image.open(io.BytesIO(pix.tobytes("png")))))
    return "\n".join(texts), images


def read_docx(path):
    x = zipfile.ZipFile(path).read("word/document.xml").decode("utf8", "ignore")
    paras = re.findall(r"<w:p[ >].*?</w:p>", x, re.S)
    return "\n".join("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paras), []


def read_doc(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pptx":
        return read_pptx(path)
    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".docx":
        return read_docx(path)
    if ext in IMG_EXT:
        return "", [to_data_url(Image.open(path))]
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read(), []


# ---------------- AI ----------------
def chat(api, messages):
    url = api["base_url"].rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    body = json.dumps({"model": api["model"], "messages": messages,
                       "temperature": 0.7}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + api["api_key"]})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API error {e.code}: {e.read().decode('utf-8', 'ignore')[:400]}")
    return data["choices"][0]["message"]["content"] or ""


def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("Jawaban AI tidak berisi JSON:\n" + text[:300])
    obj = json.loads(text[a:b + 1])
    paras = obj.get("paragraf") or obj.get("paragraphs") or []
    if isinstance(paras, str):
        paras = [p for p in paras.split("\n") if p.strip()]
    return {"pemateri": str(obj.get("pemateri") or "").strip(),
            "judul": str(obj.get("judul") or "").strip(),
            "paragraf": [str(p).strip() for p in paras if str(p).strip()]}


def system_prompt():
    rules = ""
    p = os.path.join(ROOT, "Aturan", "Skills.txt")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            rules = f.read()
    return ("Kamu membantu mahasiswa Indonesia menulis tugas tulis tangan berdasarkan materi "
            "yang diberikan.\n\n" + rules + "\n\n"
            "ATURAN FORMAT (wajib):\n"
            "- Jawab HANYA dengan JSON: {\"pemateri\": \"...\", \"judul\": \"...\", "
            "\"paragraf\": [\"...\", \"...\"]}\n"
            "- pemateri: nama lengkap dan gelar pemateri/penulis materi persis seperti di materi "
            "(boleh ditambah jabatan/instansi dalam kurung). Kalau tidak ada nama orang, isi nama "
            "instansinya. Kalau tidak ada sama sekali, isi string kosong.\n"
            "- judul: judul materi persis seperti di materi.\n"
            "- paragraf: isi tulisan, tiap item satu paragraf biasa. Tanpa judul bagian, tanpa "
            "poin/bullet, tanpa markdown, tanpa emoji.\n"
            "- Jangan pakai simbol # @ & dan jangan menulis kata tagar/hashtag, alamat email, "
            "atau link.\n"
            "- Jangan mengarang fakta, angka, atau nama yang tidak ada di materi.")


def ask_ai(api, instruksi, fname, text, images, target_chars):
    user = (f"Instruksi tugas: {instruksi}\n\n"
            f"Panjang tulisan: sekitar {target_chars} karakter total (harus pas untuk "
            f"tulisan tangan sesuai jumlah halaman yang diminta), 5 sampai 8 paragraf.\n\n"
            f"Nama file materi: {fname}\n\nIsi materi:\n{text[:30000]}")
    msgs = [{"role": "system", "content": system_prompt()}]
    if images:
        content = [{"type": "text", "text": user + "\n\nGambar slide/halaman materi terlampir."}]
        content += [{"type": "image_url", "image_url": {"url": u}} for u in images]
        msgs.append({"role": "user", "content": content})
        try:
            return parse_json(chat(api, msgs)), msgs
        except RuntimeError as e:
            print(f"   (model tidak menerima gambar, lanjut pakai teks saja: {str(e)[:80]})")
            msgs[-1] = {"role": "user", "content": user}
    else:
        msgs.append({"role": "user", "content": user})
    return parse_json(chat(api, msgs)), msgs


def revise(api, msgs, res, target_chars, longer):
    arah = "Perpanjang" if longer else "Persingkat"
    msgs = msgs + [{"role": "assistant", "content": json.dumps(res, ensure_ascii=False)},
                   {"role": "user", "content":
                    f"{arah} tulisan itu menjadi sekitar {target_chars} karakter total. "
                    "Pemateri dan judul tetap sama. Jawab HANYA dengan JSON yang sama formatnya."}]
    return parse_json(chat(api, msgs)), msgs


# ---------------- render ----------------
def header_lines(ident, res):
    lines = list(ident)
    if res["pemateri"]:
        lines.append("Pemateri : " + res["pemateri"])
    if res["judul"]:
        lines.append("Judul : " + res["judul"])
    return lines


def render(ident, res):
    flow = engine.Flow()
    for t in header_lines(ident, res):
        flow.ident(t)
    flow.blank()
    for p in res["paragraf"]:
        flow.para(p, indent=True)
    return flow


def target_for(ident, res, pages):
    n_head = sum(len(engine.wrap_ident(engine.clean(t))) for t in header_lines(ident, res))
    rows = len(engine.LINES) * pages - n_head - 1
    return int(rows * engine.chars_per_line() * 0.88)


def write_one(api, ident, instruksi, path, pages):
    fname = os.path.basename(path)
    print(f"\n== {fname}")
    text, images = read_doc(path)
    print(f"   teks {len(text)} karakter, {len(images)} gambar")
    est = target_for(ident, {"pemateri": "x" * 40, "judul": "x" * 60}, pages)
    print("   AI sedang menulis...")
    res, msgs = ask_ai(api, instruksi, fname, text, images, est)
    for attempt in range(4):
        flow = render(ident, res)
        fill = flow.fill()
        print(f"   percobaan {attempt + 1}: {fill:.2f} halaman (target {pages})")
        if pages - 0.25 <= fill <= pages or attempt == 3:
            break
        cur = sum(len(p) for p in res["paragraf"])
        tgt = int(cur * (pages - 0.08) / max(fill, 0.1))
        res, msgs = revise(api, msgs, res, tgt, longer=fill < pages)
    # masih kelebihan: buang kalimat terakhir sampai muat
    while flow.fill() > pages and res["paragraf"]:
        last = res["paragraf"][-1]
        cut = last.rsplit(". ", 1)
        if len(cut) == 2 and len(cut[0]) > 40:
            res["paragraf"][-1] = cut[0] + "."
        else:
            res["paragraf"].pop()
        flow = render(ident, res)
    print(f"   selesai: {res['pemateri'] or '-'} | {res['judul'] or '-'}")
    return res, flow.pages


def main():
    print("=" * 60)
    print(" AI TULIS - resume tulisan tangan otomatis")
    print("=" * 60)
    cfg = load_cfg()

    nama = ask("\nNama", cfg.get("nama", ""))
    nim = ask("NIM (boleh kosong)", cfg.get("nim", ""))

    fonts = sorted(f for f in glob.glob("template-tulisan/*.ttf") if not f.endswith("_var.ttf"))
    if not fonts:
        print("\nBelum ada font tulisan tangan di folder template-tulisan.\n"
              "Taruh file .ttf tulisan tanganmu di sana (lihat CARA-PAKAI.txt), atau tempel path-nya.")
    font = choose("Tulisan tangan siapa?", fonts, cfg.get("font", ""))
    bgs = sorted(glob.glob("background/*.png") + glob.glob("background/*.jpg") + glob.glob("background/*.jpeg"))
    bg = choose("Background kertas:", bgs, cfg.get("background", ""))
    mats = sorted(d for d in glob.glob("materi/*") if os.path.isdir(d))
    materi = choose("Folder materi (isi: pptx/pdf/docx/txt/gambar, 1 file = 1 materi):",
                    mats, cfg.get("materi", ""))

    instruksi = ask("\nInstruksi tugas (Enter = resume biasa)", cfg.get("instruksi", DEFAULT_INSTRUKSI))
    pages = int(ask("Jumlah halaman per materi", str(cfg.get("halaman", 1))) or 1)

    print("\n-- Pengaturan AI (OpenAI compatible) --")
    base_url = ask("Base URL", cfg.get("base_url", "https://api.openai.com/v1"))
    model = ask("Model name", cfg.get("model", ""))
    key = ask_secret("API key", bool(cfg.get("api_key"))) or cfg.get("api_key", "")

    for label, val in (("Font", font), ("Background", bg), ("Folder materi", materi)):
        if not os.path.exists(val):
            sys.exit(f"\n{label} tidak ditemukan: {val}")
    if not (model and key):
        sys.exit("\nModel name dan API key wajib diisi.")

    cfg.update(nama=nama, nim=nim, font=font, background=bg, materi=materi,
               instruksi=instruksi, halaman=pages, base_url=base_url, model=model)
    if ask("Simpan pengaturan (termasuk API key) untuk lain kali? (y/n)", "y").lower().startswith("y"):
        cfg["api_key"] = key
        save_cfg(cfg)
        print(f"   tersimpan di {CFG_FILE}")
    api = {"base_url": base_url, "model": model, "api_key": key}

    files = sorted(f for f in glob.glob(os.path.join(materi, "*"))
                   if f.lower().endswith(DOC_EXT + IMG_EXT))
    if not files:
        sys.exit(f"\nTidak ada file materi di {materi}")
    nama_materi = os.path.basename(os.path.normpath(materi))
    out_dir = os.path.join("output", nama_materi)
    os.makedirs(out_dir, exist_ok=True)

    engine.setup(bg, font)
    ident = [f"Nama : {nama}"] + ([f"Nim : {nim}"] if nim else [])

    all_pages, md = [], [f"# {nama_materi}\n"]
    for path in files:
        try:
            res, pgs = write_one(api, ident, instruksi, path, pages)
        except Exception as e:
            print(f"   GAGAL: {e}")
            continue
        all_pages += pgs
        md.append(f"\n## {os.path.basename(path)}\nPemateri: {res['pemateri']}\n"
                  f"Judul: {res['judul']}\n\n" + "\n\n".join(res["paragraf"]) + "\n")

    if not all_pages:
        sys.exit("\nTidak ada halaman yang berhasil dibuat.")
    for old in glob.glob(os.path.join(out_dir, "halaman_*.png")):
        os.remove(old)
    pdf = fitz.open()
    for i, pg in enumerate(all_pages, 1):
        fn = os.path.join(out_dir, f"halaman_{i:02d}.png")
        pg.save(fn)
        w, h = pg.size
        page = pdf.new_page(width=595, height=595 * h / w)
        page.insert_image(page.rect, filename=fn)
    pdf_path = os.path.join(out_dir, nama_materi + ".pdf")
    pdf.save(pdf_path)
    with open(os.path.join(out_dir, "teks.md"), "w", encoding="utf-8") as f:
        f.write("".join(md))
    print(f"\nSELESAI: {len(all_pages)} halaman")
    print(f"  PDF  : {os.path.abspath(pdf_path)}")
    print(f"  Teks : {os.path.abspath(os.path.join(out_dir, 'teks.md'))}")
    if os.name == "nt" and not os.environ.get("AI_TULIS_NO_OPEN"):
        os.startfile(os.path.abspath(out_dir))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDibatalkan.")
