"""
يبني صور صفحات مصحف المدينة النبوية طبعة ١٤٤١هـ (مجمع الملك فهد) من النسخة الرقمية PDF.

طبعة ١٤٤١ بلا إطار مطبوع، فلا نبحث عن إطار كما في بناء ١٤٠٥، بل نضبط شبكة الأسطر
الخمسة عشر على الصفحة مباشرة: نبحث عن البداية والخطوة اللتين يقع عندهما أكبر قدر من الحبر
على مراكز الخانات وأقلّه بين الخانات. ثم نقصّ بحيث يكون لكل سطر خانة متساوية، فتنطبق
الأسطر على طبقة الكلمات الشفافة في التطبيق.

الورق يُجعل أبيض ناصعًا، فيأخذ لون الصفحة من سمة التطبيق.

الاستعمال:
    build_scan1441.py <ملف PDF> <مجلد الإخراج> [أرقام صفحات مفصولة بفواصل]
الأخير اختياري: إن وُضع بُنيت تلك الصفحات وحدها، وحُفظت معها الصفحة الأصلية قبل القصّ
باسم raw_NNN.webp للمراجعة.
"""
import sys, os, json
from multiprocessing import Pool
import numpy as np
from PIL import Image
import fitz   # pymupdf

OUT_W = 1600          # أوسع من بناء ١٤٠٥ (١٠٨٠) ليبقى واضحًا عند التكبير
RENDER_W = 2400       # دقة التصيير قبل القصّ
PAGES = 604

SLOTS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'slot_types.json')))


def render(pdf_path, pdf_index):
    """صفحة PDF → صورة PIL بعرض RENDER_W."""
    doc = fitz.open(pdf_path)
    page = doc[pdf_index]
    zoom = RENDER_W / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    doc.close()
    return img


def fit_grid(prof, h, tmask):
    """أفضل (خطوة، بداية) لشبكة ١٥ سطرًا: أكثر حبر على المراكز وأقلّه بين المراكز."""
    best = (-1e9, 0, 0)
    for pitch in np.arange(h / 22.0, h / 13.0, max(0.5, h / 4000.0)):
        if pitch * 14 >= h: continue
        lo = max(0.0, h * 0.005)
        hi = min(h - pitch * 14 - 1, h * 0.35)
        if hi <= lo: continue
        for c0 in np.arange(lo, hi, max(1.0, h / 1200.0)):
            idx = (c0 + pitch * np.arange(15)).astype(int)
            mid = (c0 + pitch * (np.arange(14) + 0.5)).astype(int)
            if idx[-1] >= h: continue
            sc = prof[idx][tmask].sum() - 0.7 * prof[mid].sum()
            if sc > best[0]: best = (sc, pitch, c0)
    return best[1], best[2]


def process(args):
    page, pdf_path, pdf_index, outdir, raw = args
    tmask = np.array([ch == 't' for ch in SLOTS[page - 1]]) if len(SLOTS[page - 1]) == 15 else np.ones(15, bool)
    im = render(pdf_path, pdf_index)
    if raw:
        rw = 1200; im.resize((rw, round(im.height * rw / im.width)), Image.LANCZOS) \
              .save(os.path.join(outdir, f'raw_{page:03d}.webp'), quality=72, method=4)
    a = np.asarray(im).astype(float); H, W, _ = a.shape

    # الحبر: داكن وغير مشبع اللون (فتُستثنى دوائر أرقام الآيات الزرقاء والزخرفة الملوّنة)
    ink = (a.mean(2) < 120) & ((a.max(2) - a.min(2)) < 70)
    k = max(9, int(H * 0.008))
    prof = np.convolve(ink.mean(1), np.ones(k) / k, 'same')
    pitch, c0 = fit_grid(prof, H, tmask)

    cols = np.where(ink.mean(0) > 0.002)[0]
    l, r = (int(cols[0]), int(cols[-1])) if len(cols) else (0, W - 1)
    t = c0 - pitch / 2; b = c0 + pitch * 14.5
    box = (max(0, l - 2), max(0, int(t)), min(W, r + 3), min(H, int(b)))
    cr = np.asarray(im.crop(box)).astype(float)

    # الورق أبيض ناصع: نقسم على لون الورق المقيس، فيبقى الحبر والزخرفة بألوانهما
    flat = cr.reshape(-1, 3)
    bright = flat[flat.mean(1) > 200]
    paper = np.median(bright, axis=0) if len(bright) else np.array([255., 255., 255.])
    o = (np.clip(cr / paper, 0, 1) * 255).clip(0, 255).astype(np.uint8)

    img = Image.fromarray(o)
    oh = round(img.height * OUT_W / img.width)
    img = img.resize((OUT_W, oh), Image.LANCZOS)
    img.save(os.path.join(outdir, f'{page:03d}.webp'), quality=80, method=6)
    return page, oh / OUT_W, float(pitch), (H, W, box)


def main(pdf_path, outdir, only=None):
    os.makedirs(outdir, exist_ok=True)
    doc = fitz.open(pdf_path); n = doc.page_count
    r0 = doc[0].rect; doc.close()
    off = n - PAGES   # الصفحة ٦٠٤ آخر صفحات المصحف، فنحاذي من الآخر
    print(f'صفحات الملف: {n}، مقاس الصفحة: {r0.width:.0f}×{r0.height:.0f}، الإزاحة: {off}'
          f'  (صفحة المصحف ٣ = صفحة الملف {3 + off})', flush=True)
    if off < 0: sys.exit('الملف أقل من ٦٠٤ صفحات، فليس مصحفًا كاملًا')

    wanted = [int(x) for x in only.split(',')] if only else list(range(3, PAGES + 1))
    jobs = [(p, pdf_path, p - 1 + off, outdir, bool(only)) for p in wanted]
    with Pool(min(os.cpu_count(), 8)) as pool:
        res = sorted(pool.map(process, jobs))

    for p, ratio, pitch, (H, W, box) in res:
        print(f'صفحة {p}: الصورة {W}×{H}، القصّ {box}، الخطوة {pitch:.1f}، النسبة {ratio:.4f}', flush=True)
    idx = {str(p): round(ratio, 4) for p, ratio, _, _ in res}
    if only:
        print('عيّنة فقط، فلم يُكتب index.json')
    else:
        json.dump({'w': OUT_W, 'ratio': idx}, open(os.path.join(outdir, 'index.json'), 'w'))


if __name__ == '__main__':
    main(*sys.argv[1:4])
