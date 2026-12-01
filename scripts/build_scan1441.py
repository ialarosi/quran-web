"""
يبني صور صفحات مصحف المدينة النبوية طبعة ١٤٤١هـ (مجمع الملك فهد) بلا إطار، من النسخة الرقمية PDF.

لكل صفحة من ٣ إلى ٦٠٤:
- نصيّر صفحة الـ PDF صورة بدقة عالية، ثم نحدد الإطار الداخلي.
- نحدد مراكز الأسطر الخمسة عشر ونقصّ بحيث يكون لكل سطر خانة متساوية، فتنطبق الأسطر
  على طبقة الكلمات الشفافة في التطبيق تمامًا كما في طبعة ١٤٠٥.
- نجعل الورق أبيض ناصعًا (لا كخلفية التطبيق كما في بناء ١٤٠٥)، فيأخذ لون الصفحة من السمة.
- نحفظ webp بعرض ثابت، ونكتب index.json بنسبة ارتفاع كل صفحة إلى عرضها.

الاستعمال:
    build_scan1441.py <ملف PDF> <مجلد الإخراج> [أرقام صفحات مفصولة بفواصل]
الأخير اختياري: إن وُضع بُنيت تلك الصفحات وحدها (للتجربة قبل بناء المصحف كله).
"""
import sys, os, json
from multiprocessing import Pool
import numpy as np
from PIL import Image
import fitz   # pymupdf

OUT_W = 1600          # أوسع من بناء ١٤٠٥ (١٠٨٠) ليبقى واضحًا عند التكبير
RENDER_W = 2400       # دقة التصيير قبل القصّ
PAGES = 604


def groups(idx):
    g = []
    for i in idx:
        if g and i - g[-1][-1] <= 3: g[-1].append(i)
        else: g.append([i])
    return [(x[0], x[-1]) for x in g]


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


def process(args):
    page, pdf_path, pdf_index, outdir = args
    tmask = np.array([ch == 't' for ch in SLOTS[page - 1]]) if len(SLOTS[page - 1]) == 15 else np.ones(15, bool)
    im = render(pdf_path, pdf_index)
    a = np.asarray(im).astype(float); H, W, _ = a.shape

    # الإطار الداخلي: أطول الخطوط الداكنة. نوافذ أوسع من بناء ١٤٠٥ لأن هوامش هذه الطبعة تختلف،
    # وإن لم يُعثر عليه نأخذ الموضع المعتاد نسبةً إلى الصفحة.
    def edge(prof, n, first, lo, hi, default):
        for thr in (0.5, 0.35, 0.22, 0.14):
            g = [x for x in groups(np.where(prof > thr)[0]) if lo * n < x[0] < hi * n]
            if g: return (max(e for _, e in g) if first else min(st for st, _ in g)), True
        return int(default * n), False

    dark = a.mean(2) < 150
    pr, pc = dark.mean(1), dark.mean(0)
    top, ok1 = edge(pr, H, True, 0.04, 0.20, 0.10)
    bot, ok2 = edge(pr, H, False, 0.80, 0.97, 0.90)
    lef, ok3 = edge(pc, W, True, 0.02, 0.30, 0.09)
    rig, ok4 = edge(pc, W, False, 0.70, 0.99, 0.91)
    ok = ok1 and ok2 and ok3 and ok4
    if not ok: print('frame fallback', page, ok1, ok2, ok3, ok4, flush=True)

    pad = max(4, int(H * 0.004))
    x0, y0 = lef + pad, top + pad
    c = a[y0:bot - pad, x0:rig - pad]
    ink = (c.mean(2) < 110) & ((c.max(2) - c.min(2)) < 60)
    k = max(9, int(c.shape[0] * 0.012))
    prof = np.convolve(ink.mean(1), np.ones(k) / k, 'same'); h = len(prof)

    # شبكة الأسطر: ١٥ خانة متساوية. نبحث عن البداية والخطوة اللتين يقع عندهما أكبر قدر من الحبر
    # على مراكز الخانات. والمدى هنا أوسع من بناء ١٤٠٥ لأن الإطار يختلف، فيُضبط بعد تجربة العيّنة.
    best = (-1, 0, 0)
    for pitch in np.arange(0.060 * h, 0.072 * h, 0.25):
        for c0 in np.arange(0.020 * h, 0.075 * h, 0.5):
            idx = (c0 + pitch * np.arange(15)).astype(int)
            if idx[-1] >= h or idx[0] < 0: continue
            sc = prof[idx][tmask].sum()
            if sc > best[0]: best = (sc, pitch, c0)
    _, pitch, c0 = best

    cols = np.where(ink.mean(0) > 0.002)[0]
    l, r = (cols[0], cols[-1]) if len(cols) else (0, c.shape[1] - 1)
    t = c0 - pitch / 2; b = c0 + pitch * 14.5
    box = (int(x0 + l), int(y0 + t), int(x0 + r + 1), int(y0 + b))
    cr = np.asarray(im.crop(box)).astype(float)

    # الورق أبيض ناصع: نقسم على لون الورق المقيس، فيبقى الحبر والزخرفة بألوانهما
    flat = cr.reshape(-1, 3)
    paper = np.median(flat[flat.mean(1) > 200], axis=0) if (flat.mean(1) > 200).any() else np.array([255., 255., 255.])
    o = (np.clip(cr / paper, 0, 1) * 255).clip(0, 255).astype(np.uint8)

    img = Image.fromarray(o)
    oh = round(img.height * OUT_W / img.width)
    img = img.resize((OUT_W, oh), Image.LANCZOS)
    img.save(os.path.join(outdir, f'{page:03d}.webp'), quality=80, method=6)
    return page, oh / OUT_W, float(pitch), ok


def main(pdf_path, outdir, only=None):
    os.makedirs(outdir, exist_ok=True)
    doc = fitz.open(pdf_path); n = doc.page_count; doc.close()
    # الصفحة ٦٠٤ آخر صفحات المصحف، فنحاذي من الآخر ونتجاوز الأغلفة في أول الملف
    off = n - PAGES
    print(f'صفحات الملف: {n}، الإزاحة المحسوبة: {off}  (صفحة المصحف ٣ = صفحة الملف {3 + off})', flush=True)
    if off < 0: sys.exit('الملف أقل من ٦٠٤ صفحات، فليس مصحفًا كاملًا')

    wanted = [int(x) for x in only.split(',')] if only else list(range(3, PAGES + 1))
    jobs = [(p, pdf_path, p - 1 + off, outdir) for p in wanted]
    with Pool(min(os.cpu_count(), 8)) as pool:
        res = sorted(pool.map(process, jobs))

    idx = {str(p): round(ratio, 4) for p, ratio, _, _ in res}
    print('نسبة الارتفاع:', min(idx.values()), '→', max(idx.values()))
    print('الخطوة:', round(min(r[2] for r in res), 1), '→', round(max(r[2] for r in res), 1))
    bad = [p for p, _, _, ok in res if not ok]
    if bad: print('صفحات لم يُعثر على إطارها:', bad[:40], 'المجموع', len(bad))
    if only:
        print('عيّنة فقط، فلم يُكتب index.json')
    else:
        json.dump({'w': OUT_W, 'ratio': idx}, open(os.path.join(outdir, 'index.json'), 'w'))


if __name__ == '__main__':
    main(*sys.argv[1:4])
