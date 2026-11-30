# maps-scraper-app

**تطبيق مسح خرائط حيّ، يعمل على الإنترنت فقط** — شاشة خريطة + مسح مباشر + تسجيل بيانات،
بدقّة عالية وتحقّق من الاكتمال. إعادة بناء نظيفة مستلهمة من
[gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper) مع قدرات أوسع.

A clean, internet-only, live **map scanner** with a built-in live map screen,
streaming progress, strong completeness verification, and data recording.

---

## مصادر البيانات / Data sources (فقط هذه — nothing else, no offline packages)

| Provider | Source | Mode |
|---|---|---|
| `osm` | **OpenStreetMap** (Nominatim search + Overpass area scan) | live internet |
| `overture` | **Overture Maps Foundation** open data (`places` theme, GeoParquet over the internet via DuckDB) | live internet |
| `google` | **Google Maps** public scraping (`maps.google.com/search?tbm=map`) | live internet |

**لا حزم بدون إنترنت.** التطبيق **internet-only**: لا خرائط مدمجة، لا حزم دون اتصال،
ويشترط اتصالاً فعّالاً بالإنترنت. الطبقة الأساسية للخريطة من OSM، والبحث الحيّ من OSM + Overture
(+ خيار تجريد Google Maps). يُرفض العمل بوضوح إذا لم يكن هناك اتصال.

> ملاحظة حول تفسير الطلب: طُلب "فقط Overture + OpenStreetMap" لمصادر البيانات وطبقة الخريطة
> مع مطلب منفصل لكشط Google Maps. لذلك: الخريطة والمصادر المفتوحة = OSM + Overture فقط،
> وكشط Google Maps متاح كخيار إضافي للتسجيل. لا توجد مصادر أخرى.

---

## التشغيل / Run

```bash
pip install -e .            # core has no required deps; add '.[overture]' for Overture
# or just set PYTHONPATH=src

# Live map + scanning screen (open http://127.0.0.1:8000)
python -m maps_scraper_app serve --host 127.0.0.1 --port 8000

# CLI scan
python -m maps_scraper_app scan "restaurants" \
  --providers osm,overture,google \
  --lat 24.7136 --lon 46.6753 --radius 2000 \
  --cell-size 800 --require phone,website \
  --out outputs/run1 --json

# Check internet (internet-only app)
python -m maps_scraper_app check
```

## الشاشة المطلوبة / Live map + scanning screen

`GET /` (alias `/map`): خريطة Leaflet + OSM (إنترنت)، حقول البحث، اختيار المصادر،
تقسيم المنطقة للاكتمال، **بثّ حيّ (SSE)** للنتائج والتقدّم، أعداد حيّة
(مطابقة/فريدة/كل/طلبات)، تقرير **تحقّق الاكتمال**، وتنزيل النتائج
(JSONL/CSV + run + verification).

### API
- `GET /api/health`, `GET /api/online`, `GET /api/providers`
- `POST /api/scan` → `{scan_id, events}` (JSON body: query, providers, bbox, lat/lon/radius_m, categories, required_fields, min_rating, max_results, cell_size_m, language, country_code, out_dir)
- `GET /api/scan/<id>/events` → **Server-Sent Events** (start/online/tiles/found/progress/merge/error/done/fatal)
- `GET /api/scan/<id>/results` → full result
- `GET /api/scan/<id>/results.jsonl|results.csv|verification.json|run.json`

---

## الدقّة وعدم ترك أي شيء (Precision & completeness)

- **تقسيم شبكي (tiling)**: المنطقة تُقسّم لخلايا `cell_size_m` ويُمسح كلٌّ على حدة (المزوّدات تُقتطع النتائج لكل استعلام).
- **ترحيل (pagination)**: Google `!8i` offset بخطوات 20، Overpass لكل خلية، Nominatim.
- **معرّف ثابت**: `stable_id` لكل نتيجة.
- **إزالة تكرار عابرة للمزوّدات**: تُوسم `duplicate_of` ولا تُحذف (لا يُفقد شيء).
- **التحقّق**: `verify_completeness` يطابق العدد مع إجمالي المزوّد إن وُجد، ويتحقّق أن كل نتيجة تستوفي الفلاتر المطلوبة، ويرصد `unmet_requirements`، `count_shortfall`، `provider_errors`، `complete`.
- **الحقول المطلوبة**: `required_fields` (phone, website, email, opening_hours, address, rating, categories, city, country, postcode, lat, lon, name...) — ما ينقص يُعلَّم `incomplete` ويظهر في التحقّق، ولا يُسقَط.
- **لا حدّ افتراضي**: `max_results=None` = لا حدّ لعدم ترك أي شيء.

## التسجيل / Data recording

لكل تشغيل دليل إخراج:
`results.jsonl` (كامل غير مفقود)، `results.csv`، `run.json` (المعطيات + المدد)، `verification.json` (تقرير الاكتمال).

---

## الأخلاقيات والقانون / Ethics & legal

- **Google Maps**: كشط البيانات **الظاهرة للعامة** فقط؛ لا تجاوز تسجيل الدخول، لا تجاوز جدران الدفع، لا تجاوز ضوابط منع الروبوتات؛ تحديد معدّل (rate limiting) وretry/backoff. **شروط خدمة Google تقيّد الكشط** — الاستخدام على مسؤوليتك، ويُفضّل البيانات المفتوحة (OSM/Overture). راجع `docs/LEGAL.md`.
- **OpenStreetMap**: ODbL؛ `User-Agent` واضح وحدّ 1 طلب/ثانية لـ Nominatim.
- **Overture**: بيانات مفتوحة بتراخيصها الخاصة.
- لا ترسل أي بيانات حسّاسة؛ لا يتم تخزين أسرار.

---

## الاختبارات / Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -t . -v
```
31 اختباراً أوفلاين (تحليل + دقّة + اكتمال + جغرافيا + مزوّدات).

## البنية / Architecture

```
src/maps_scraper_app/
  core/      model, geo, http, connectivity, events, dedup, recorder, scanner
  providers/ base, osm, overture, google
  web/       index.html, app.js, style.css  (Leaflet + OSM, internet-only)
  app.py     stdlib web server + SSE
  cli.py     CLI
```
مرجعياً تم دراسة `gosom/google-maps-scraper` محلياً وإعادة صياغتها بشكل أنظف وأقوى؛ المشروع الجديد مستقل.
