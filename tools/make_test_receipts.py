"""
평가용 합성 영수증 생성기.

각 영수증은 이미지(.jpg)와 정답(.json)을 함께 만든다.
  python tools/make_test_receipts.py [--font-dir /mnt/c/Windows/Fonts]

필요 패키지: pillow, numpy (requirements-dev.txt)
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "receipts"

# ─────────────────────────────────────────────
# 영수증 정의
#   cols: 3 = 품명/수량/금액, 4 = 품명/단가/수량/금액
#   degrade: 사진처럼 망가뜨리는 옵션
# ─────────────────────────────────────────────
RECEIPTS = {
    # 1) 깨끗한 스캔 + '계란' 함정 (기존 정규식의 '계' 키워드에 걸림)
    "01_clean_mart": {
        "header": ["행복마트 강남점", "서울시 강남구 테헤란로 123", "2026-12-28 14:32"],
        "cols": 3,
        "items": [("우유", 2, 2800), ("식빵", 1, 3200), ("계란", 1, 7900), ("사과", 3, 3000)],
        "footer": [("합계", "TOTAL"), ("신용카드", "TOTAL")],
        "payment": {"card": "TOTAL", "cash": None},
        "date": "2026-12-28",
        "degrade": None,
    },
    # 2) 휴대폰 사진: 그림자 + 바랜 잉크 + 4° 기울기 + 흐림 + 노이즈
    "02_photo_cafe": {
        "header": ["행복카페 역삼점", "사업자 123-45-67890", "2026-12-28 15:10"],
        "cols": 3,
        "items": [("아메리카노", 2, 4500), ("카페라떼", 1, 5500), ("치즈케이크", 1, 6800),
                  ("크루아상", 2, 3800), ("생수", 3, 1000)],
        "footer": [("합계", "TOTAL"), ("신용카드", "TOTAL")],
        "payment": {"card": "TOTAL", "cash": None},
        "date": "2026-12-28",
        "degrade": {"rotate": 4.0, "blur": 1.1, "shadow": 0.45, "noise": 14, "paper": (236, 228, 205),
                    "ink": (95, 90, 85), "quality": 70},
    },
    # 3) 현금 결제: 받은금액/거스름돈/부가세/카드번호 함정 + 영어 품목(o, l 오탈자 보정 함정)
    "03_cash_restaurant": {
        "header": ["맛있는식당", "TEL 02-555-1234", "2026-12-27 19:45"],
        "cols": 4,
        "items": [("김치찌개", 2, 8000), ("공기밥", 2, 1000), ("계란말이", 1, 9000), ("Coca Cola", 1, 2000)],
        "footer": [("과세물품가액", "SUPPLY"), ("부가세", "VAT"), ("합계금액", "TOTAL"),
                   ("받은금액", 50000), ("거스름돈", "CHANGE")],
        "payment": {"card": None, "cash": "TOTAL"},
        "date": "2026-12-27",
        "degrade": {"rotate": -1.5, "blur": 0.6, "shadow": 0.75, "noise": 6, "paper": (245, 242, 235),
                    "ink": (40, 40, 40), "quality": 85},
    },
    # 4) 실제 휴대폰 해상도(3024x4032) 사진 — 파일이 1MB를 넘는다 (OCR.space 무료 한도)
    "04_bigphoto_mart": {
        "header": ["알뜰마트 신촌점", "서울시 서대문구 연세로 50", "2026-12-26 11:05"],
        "cols": 3,
        "items": [("바나나", 1, 4980), ("두부", 2, 1800), ("라면", 1, 4500), ("콜라", 2, 2200), ("휴지", 1, 12900)],
        "footer": [("합계", "TOTAL"), ("신용카드", "TOTAL")],
        "payment": {"card": "TOTAL", "cash": None},
        "date": "2026-12-26",
        "degrade": {"rotate": 2.0, "blur": 2.0, "shadow": 0.6, "noise": 10, "paper": (240, 236, 225),
                    "ink": (60, 58, 55), "quality": 92, "canvas": (3024, 4032), "scale": 3.6},
    },
}


def build_truth(spec):
    items = [{"name": n, "qty": q, "price": q * u, "unit_price": u} for n, q, u in spec["items"]]
    total = sum(i["price"] for i in items)
    supply = round(total / 1.1)
    values = {"TOTAL": total, "SUPPLY": supply, "VAT": total - supply}
    footer = []
    for label, v in spec["footer"]:
        if v == "CHANGE":
            tendered = next(x for l, x in spec["footer"] if l == "받은금액")
            v = tendered - total
        footer.append((label, values.get(v, v)))
    pay = {k: (values.get(v, v) if v else None) for k, v in spec["payment"].items()}
    return items, total, footer, pay


def render(name, spec, font_dir: Path):
    d = spec["degrade"] or {}
    s = d.get("scale", 1.0)
    f = ImageFont.truetype(str(font_dir / "malgun.ttf"), int(28 * s))
    fb = ImageFont.truetype(str(font_dir / "malgunbd.ttf"), int(34 * s))
    items, total, footer, pay = build_truth(spec)

    rows = [(spec["header"][0], fb, "c")] + [(h, f, "c") for h in spec["header"][1:]]
    rows.append(("-" * 42, f, "c"))
    if spec["cols"] == 3:
        rows.append((("품명", "", "수량", "금액"), f, "t"))
    else:
        rows.append((("품명", "단가", "수량", "금액"), f, "t"))
    rows.append(("-" * 42, f, "c"))
    for it in items:
        unit = f"{it['unit_price']:,}" if spec["cols"] == 4 else ""
        rows.append(((it["name"], unit, str(it["qty"]), f"{it['price']:,}"), f, "t"))
    rows.append(("-" * 42, f, "c"))
    for label, v in footer:
        font = fb if label in ("합계", "합계금액") else f
        rows.append(((label, "", "", f"{v:,}"), font, "t"))
    if pay["card"]:
        rows.append(("카드번호 9410-12**-****-3456", f, "c"))
    rows.append(("-" * 42, f, "c"))
    rows.append(("감사합니다", f, "c"))

    W = int(680 * s)
    line_h = int(50 * s)
    H = int(80 * s) + line_h * len(rows)
    paper = d.get("paper", (255, 255, 255))
    ink = d.get("ink", (0, 0, 0))
    im = Image.new("RGB", (W, H), paper)
    dr = ImageDraw.Draw(im)
    y = int(40 * s)
    x_unit, x_qty = int(330 * s), int(450 * s)
    for txt, font, kind in rows:
        if kind == "c":
            dr.text(((W - dr.textlength(txt, font=font)) / 2, y), txt, font=font, fill=ink)
        else:
            a, unit, qty, amt = txt
            dr.text((int(50 * s), y), a, font=font, fill=ink)
            if unit:
                dr.text((x_unit + int(80 * s) - dr.textlength(unit, font=font), y), unit, font=font, fill=ink)
            if qty:
                dr.text((x_qty, y), qty, font=font, fill=ink)
            dr.text((W - int(50 * s) - dr.textlength(amt, font=font), y), amt, font=font, fill=ink)
        y += line_h

    if d:
        im = im.filter(ImageFilter.GaussianBlur(d["blur"]))
        im = im.rotate(d["rotate"], resample=Image.BICUBIC, expand=True, fillcolor=paper)
        if "canvas" in d:  # 영수증이 사진 가운데 놓인 것처럼 큰 캔버스에 붙인다 (배경도 종이색 계열)
            cw, ch = d["canvas"]
            bg = Image.new("RGB", (cw, ch), tuple(int(c * 0.93) for c in paper))
            bg.paste(im, ((cw - im.width) // 2, (ch - im.height) // 2))
            im = bg
        a = np.asarray(im).astype(np.float32)
        h, w = a.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        lo = d["shadow"]
        shade = np.minimum(lo + (1 - lo) * np.clip((xx / w) * 0.6 + (yy / h) * 0.6, 0, 1), 1.0)
        a = a * shade[..., None]
        a += np.random.default_rng(hash(name) % 2**32).normal(0, d["noise"], a.shape)
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    im.save(OUT_DIR / f"{name}.jpg", quality=d.get("quality", 90))
    truth = {
        "date": spec["date"],
        "items": [{"name": i["name"], "qty": i["qty"], "price": i["price"]} for i in items],
        "total": total,
        "payment": pay,
    }
    (OUT_DIR / f"{name}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
    size_kb = (OUT_DIR / f"{name}.jpg").stat().st_size // 1024
    print(f"{name}: {im.width}x{im.height}, {size_kb} KB, total={total:,}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--font-dir", default="/mnt/c/Windows/Fonts", help="malgun.ttf / malgunbd.ttf 위치")
    args = ap.parse_args()
    for n, spec in RECEIPTS.items():
        render(n, spec, Path(args.font_dir))
