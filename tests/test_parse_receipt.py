"""금액 파싱 단위 테스트 (API 호출 없음)."""
import json
from pathlib import Path

import pytest

from services.parse_receipt_service import build_lines, parse_lines, parse_number, parse_receipt

FIXTURES = Path(__file__).parent / "fixtures"


def lines_from_text(text: str):
    return build_lines([], text)


# ─────────────────────────────────────────────
# 숫자 인식
# ─────────────────────────────────────────────
@pytest.mark.parametrize("cell, expected", [
    ("25,700", 25700),
    ("₩31,900", 31900),
    ("13.000", 13000),        # 쉼표를 마침표로 읽은 경우
    ("25‚700", 25700),        # 쉼표를 U+201A 로 읽은 경우 (실제 OCR 응답에서 발생)
    ("1O,OOO", 10000),        # O → 0
    ("2", 2),
    ("25,700원", 25700),
    ("Coca Cola", None),       # 글자 칸은 숫자로 바꾸지 않는다
    ("2026-12-28", None),
    ("14:32", None),
    ("9410-12**-****-3456", None),
])
def test_parse_number(cell, expected):
    assert parse_number(cell) == expected


# ─────────────────────────────────────────────
# 개선 전 버그 재현 케이스
# ─────────────────────────────────────────────
def test_egg_item_is_not_total():
    """'계란'의 '계'가 합계 키워드로 잡혀 총액 후보가 되던 버그."""
    r = parse_lines(lines_from_text("품명\t수량\t금액\n계란\t1\t7,900\n우유\t1\t32,000\n합계\t39,900"))
    assert r["total"] == 39900
    assert [i["name"] for i in r["items"]] == ["계란", "우유"]


def test_tendered_amount_is_not_total():
    """'받은금액 50,000'이 가장 큰 금액이라 총액으로 뽑히던 버그 (max 선택)."""
    text = "김치찌개\t2\t16,000\n공기밥\t2\t2,000\n합계금액\t18,000\n받은금액\t50,000\n거스름돈\t32,000"
    r = parse_lines(lines_from_text(text))
    assert r["total"] == 18000
    assert r["payment"]["cash"] == 18000
    assert r["checks"]["change_matches"] is True


def test_vat_and_supply_lines_are_not_items():
    text = "아메리카노\t1\t4,500\n과세물품가액\t4,091\n부가세\t409\n합계\t4,500"
    r = parse_lines(lines_from_text(text))
    assert [i["name"] for i in r["items"]] == ["아메리카노"]
    assert r["vat"] == 409


def test_english_item_name_is_not_corrupted():
    """개선 전 normalize_text 는 전체 텍스트의 O→0, l→1 을 바꿔 'Coca Cola' → 'C0ca C01a' 가 되었다."""
    r = parse_lines(lines_from_text("Coca Cola\t1\t2,000\n합계\t2,000"))
    assert r["items"][0]["name"] == "Coca Cola"


def test_card_number_is_not_payment():
    text = "라면\t1\t4,500\n합계\t4,500\n신용카드\t4,500\n카드번호\t9410-12**-****-3456"
    r = parse_lines(lines_from_text(text))
    assert r["payment"]["card"] == 4500


def test_business_number_amount_not_picked():
    """키워드 줄에 숫자가 여러 개면 마지막(오른쪽) 금액을 쓴다."""
    r = parse_lines(lines_from_text("합계 (2건)\t2\t13,000"))
    assert r["total"] == 13000


def test_duplicate_item_names_are_kept():
    """개선 전에는 품목을 이름 키 딕셔너리에 넣어 같은 이름이 덮어써졌다."""
    r = parse_lines(lines_from_text("아메리카노\t1\t4,500\n아메리카노\t1\t4,500\n합계\t9,000"))
    assert len(r["items"]) == 2
    assert r["checks"]["items_sum_matches_total"] is True


def test_unit_price_qty_amount_columns():
    r = parse_lines(lines_from_text("품명\t단가\t수량\t금액\n김치찌개\t8,000\t2\t16,000\n생수\t500\t2\t1,000"))
    assert r["items"][0] == {"name": "김치찌개", "qty": 2, "price": 16000, "unit_price": 8000}
    assert r["items"][1]["qty"] == 2 and r["items"][1]["unit_price"] == 500


def test_missing_qty_is_flagged():
    r = parse_lines(lines_from_text("사과\t9,000\n합계\t9,000"))
    assert r["items"][0]["qty"] == 1
    assert r["items"][0]["qty_inferred"] is True


def test_date_and_time():
    r = parse_lines(lines_from_text("2026.12.28 14:32\n합계\t1,000"))
    assert r["date"] == "2026-12-28" and r["time"] == "14:32"


def test_total_falls_back_to_payment():
    r = parse_lines(lines_from_text("라면\t1\t4,500\n신용카드\t4,500"))
    assert r["total"] == 4500 and r["total_source"] == "결제수단 합계"


# ─────────────────────────────────────────────
# 줄 재구성 (단어 좌표)
# ─────────────────────────────────────────────
def _w(text, left, top, width=None, height=30):
    return {"text": text, "left": left, "top": top, "width": width or 25 * len(text), "height": height}


def test_build_lines_merges_korean_characters_and_splits_columns():
    words = [_w("우", 50, 100), _w("유", 78, 100), _w("2", 400, 102, 15), _w("5,600", 520, 100, 80)]
    lines = build_lines(words)
    assert lines[0]["cells"] == ["우유", "2", "5,600"]


def test_build_lines_handles_tilted_rows():
    """3° 정도 기울어 오른쪽 금액이 아래로 처진 경우에도 같은 줄로 묶는다."""
    import math
    slope = math.tan(math.radians(3))
    words = []
    for row, (name, amount) in enumerate([("우유", "5,600"), ("식빵", "3,200"), ("계란", "7,900")]):
        y = 100 + row * 50
        words.append(_w(name, 50, y))
        words.append(_w(amount, 560, int(y + slope * 510), 80))
        for k in range(4):   # 기울기 추정용으로 글자 몇 개를 더 둔다
            words.append(_w("가", 120 + k * 28, int(y + slope * (70 + k * 28))))
    lines = build_lines(words)
    assert len(lines) == 3
    assert all(l["cells"][-1] in ("5,600", "3,200", "7,900") for l in lines)


# ─────────────────────────────────────────────
# 실제 OCR 응답 픽스처 (tools/evaluate.py --save-ocr 로 저장)
# ─────────────────────────────────────────────
@pytest.mark.parametrize("name", sorted(p.stem for p in (FIXTURES / "ocr").glob("*.json")))
def test_saved_ocr_responses(name):
    ocr = json.loads((FIXTURES / "ocr" / f"{name}.json").read_text(encoding="utf-8"))
    truth = json.loads((FIXTURES / "receipts" / f"{name}.json").read_text(encoding="utf-8"))
    r = parse_receipt(ocr["words"], ocr["text"])
    assert r["total"] == truth["total"]
    assert r["date"] == truth["date"]
    assert r["payment"] == truth["payment"]
    # 가격은 모든 품목이 정확해야 한다 (수량은 OCR이 한 자리 숫자를 놓치는 경우가 있어 별도 확인)
    assert sorted((i["name"].replace(" ", ""), i["price"]) for i in r["items"]) == \
        sorted((i["name"].replace(" ", ""), i["price"]) for i in truth["items"])
