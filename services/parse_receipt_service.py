"""
OCR 결과 → 영수증 구조화.

1단계  build_lines : OCR 단어 좌표로 '화면상의 한 줄'을 다시 만든다.
         - 한글은 글자 단위로 오므로 가까운 글자를 붙이고,
         - 간격이 넓으면 다른 칸(품명/단가/수량/금액)으로 나눈다.
         - 남은 기울기는 단어 좌표로 추정해 보정한다.
2단계  parse_lines : 줄마다 종류(품목/합계/결제/부가세/거스름돈/기타)를 정하고 금액을 뽑는다.
         - 키워드는 '줄의 맨 앞 라벨'과만 비교한다 → '계란'이 '계'(합계)로 잡히지 않는다.
         - 총액은 키워드 우선순위로 고른다 → '받은금액 50,000'을 총액으로 고르지 않는다.
         - 숫자 오탈자(O→0, l→1)는 '숫자 칸 안에서만' 고친다 → 'Coca Cola'가 'C0ca C01a'가 되지 않는다.
"""
import re
from statistics import median

# ─────────────────────────────────────────────
# 1단계: 줄 재구성
# ─────────────────────────────────────────────
CELL_GAP = 1.5     # 글자 높이의 몇 배 이상 떨어지면 다른 칸
SPACE_GAP = 0.35   # 글자 높이의 몇 배 이상 떨어지면 띄어쓰기


def _estimate_slope(words):
    """옆에 붙어 있는 단어 쌍의 높이 차로 남은 기울기(dy/dx)를 추정한다."""
    slopes = []
    ws = sorted(words, key=lambda w: w["left"])
    for i, a in enumerate(ws):
        ay = a["top"] + a["height"] / 2
        for b in ws[i + 1:i + 6]:
            dx = (b["left"] + b["width"] / 2) - (a["left"] + a["width"] / 2)
            if dx <= 0:
                continue
            by = b["top"] + b["height"] / 2
            h = (a["height"] + b["height"]) / 2
            if abs(by - ay) < h * 0.5 and dx < h * 8:
                slopes.append((by - ay) / dx)
    return median(slopes) if len(slopes) >= 5 else 0.0


def build_lines(words: list[dict], text: str = "") -> list[dict]:
    """
    반환: [{"cells": ["우유", "2", "5,600"], "text": "우유 2 5,600", "bbox": [x0, y0, x1, y1]}]
    좌표가 없으면 ParsedText 를 탭/연속 공백 기준으로 나눈다.
    """
    if not words:
        lines = []
        for raw in text.splitlines():
            cells = [c.strip() for c in re.split(r"\t|\s{2,}", raw) if c.strip()]
            if cells:
                lines.append({"cells": cells, "text": " ".join(cells), "bbox": None})
        return lines

    slope = _estimate_slope(words)
    h_med = median(w["height"] for w in words)
    for w in words:
        cx = w["left"] + w["width"] / 2
        w["_y"] = w["top"] + w["height"] / 2 - slope * cx

    rows = []
    for w in sorted(words, key=lambda w: w["_y"]):
        if rows and abs(w["_y"] - rows[-1]["y"]) < h_med * 0.55:
            row = rows[-1]
            row["words"].append(w)
            row["y"] = sum(x["_y"] for x in row["words"]) / len(row["words"])
        else:
            rows.append({"y": w["_y"], "words": [w]})

    lines = []
    for row in rows:
        ws = sorted(row["words"], key=lambda w: w["left"])
        cells, cur, prev = [], "", None
        for w in ws:
            if prev is not None:
                gap = w["left"] - (prev["left"] + prev["width"])
                h = max(prev["height"], w["height"], 1)
                if gap > h * CELL_GAP:
                    cells.append(cur)
                    cur = ""
                elif gap > h * SPACE_GAP:
                    cur += " "
            cur += w["text"]
            prev = w
        cells.append(cur)
        cells = [c.strip() for c in cells if c.strip()]
        x0 = min(w["left"] for w in ws)
        y0 = min(w["top"] for w in ws)
        x1 = max(w["left"] + w["width"] for w in ws)
        y1 = max(w["top"] + w["height"] for w in ws)
        lines.append({"cells": cells, "text": " ".join(cells), "bbox": [x0, y0, x1, y1]})
    for w in words:
        w.pop("_y", None)
    return lines


# ─────────────────────────────────────────────
# 2단계: 숫자/금액
# ─────────────────────────────────────────────
# OCR이 쉼표/마침표를 비슷하게 생긴 다른 문자로 읽는 경우 (‚ U+201A, ， 전각, ․ · ．｡ 등)
_SEPARATOR_FIX = str.maketrans({"‚": ",", "，": ",", "、": ",", "․": ".", "·": ".", "．": ".", "｡": ".", "•": "."})
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8"})
_NUMERIC_CHARS = set("0123456789,.-") | set("OoDlI|SB")
_MONEY_RE = re.compile(r"^-?\d{1,3}([,.]\d{3})+$|^-?\d+$")


def parse_number(cell: str):
    """
    숫자 칸이면 정수, 아니면 None.
    '1O,OOO' → 10000, '13.000' → 13000, '₩31,900' → 31900, '25,700원' → 25700
    """
    s = cell.translate(_SEPARATOR_FIX).replace(" ", "").replace("₩", "").replace("\\", "").rstrip("원")
    if not s or not re.search(r"\d", s):
        return None
    # 숫자·구분자·'숫자로 착각하기 쉬운 글자'로만 이루어진 칸만 고친다 ('Coca Cola' 같은 글자 칸은 제외)
    if not set(s) <= _NUMERIC_CHARS:
        return None
    s = s.translate(_DIGIT_FIX)
    if not _MONEY_RE.match(s):
        return None
    return int(re.sub(r"[,.]", "", s))


# ─────────────────────────────────────────────
# 2단계: 줄 종류 판별 (라벨의 '앞부분'만 본다)
# ─────────────────────────────────────────────
_AMT = r"금\s*[액앵약역악]"
LINE_RULES = [  # (종류, 정규식, 우선순위: 작을수록 총액으로 신뢰)
    ("change",   re.compile(r"^(거스름|거스롬|잔돈|잔액)"), None),
    ("tendered", re.compile(rf"^(받은|받음|내신|투입)\s*({_AMT}|돈)?|^현금\s*받음"), None),
    ("vat",      re.compile(r"^(부가|과세|면세|공급가|봉사료|VAT|TAX)", re.I), None),
    ("discount", re.compile(r"^(할인|에누리|쿠폰)"), None),
    ("meta",     re.compile(r"^(카드\s*번호|승인|가맹|사업자|대표|TEL|전화|주소|일시|거래|단말|POS|영수증|No\b)", re.I), None),
    ("total",    re.compile(rf"^(총\s*)?(결제\s*(할\s*)?{_AMT}|받을\s*{_AMT}|청구\s*{_AMT})"), 1),
    ("total",    re.compile(rf"^(합\s*계\s*({_AMT})?|합곗|총\s*합\s*계|총\s*({_AMT}|액|계)|계$|TOTAL)", re.I), 2),
    ("card",     re.compile(r"^(신용\s*카드|신용|카드\s*(결제|승인|금액)?|체크\s*카드)"), None),
    ("cash",     re.compile(r"^현금"), None),
    ("header",   re.compile(r"^(품\s*명|상\s*품\s*명|메\s*뉴|수\s*량|단\s*가|금\s*액)"), None),
]
DATE_RE = re.compile(r"(20\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})")
TIME_RE = re.compile(r"\b([01]?\d|2[0-3])\s*:\s*([0-5]\d)\b")


def classify(label: str):
    key = label.replace(" ", "")
    for kind, rule, prio in LINE_RULES:
        if rule.search(key) or rule.search(label):
            return kind, prio
    return None, None


def _split_line(cells):
    """앞쪽 글자 칸 = 라벨, 뒤쪽 숫자 칸 = 숫자들."""
    label_parts, nums = [], []
    for c in cells:
        n = parse_number(c)
        if n is not None and label_parts:
            nums.append(n)
        elif n is not None and not label_parts:
            nums.append(n)          # 라벨 없이 숫자만 있는 줄
        else:
            if nums:                 # 숫자 뒤에 다시 글자가 오면 그 뒤는 무시 (예: '5,600 원')
                break
            label_parts.append(c)
    return " ".join(label_parts).strip(), nums


def _parse_item(label, nums):
    """품목 줄: [단가] [수량] 금액 — 마지막 숫자가 금액."""
    price = nums[-1]
    rest = nums[:-1]
    qty = unit = None
    inferred = False
    if len(rest) >= 2:                      # 단가 수량 금액 (순서가 바뀐 영수증도 곱셈으로 확인)
        a, b = rest[-2], rest[-1]
        if 0 < b < 1000 and a * b == price:
            unit, qty = a, b
        elif 0 < a < 1000 and a * b == price:
            unit, qty = b, a
        else:
            unit, qty = a, b if 0 < b < 1000 else None
    elif len(rest) == 1:                    # 수량 금액 / 단가 금액
        x = rest[0]
        if 0 < x <= 99:
            qty = x
        elif x <= price:
            unit = x
    if qty is None:
        if unit and price % unit == 0:
            qty = price // unit
        else:
            qty, inferred = 1, True
    item = {"name": label, "qty": qty, "price": price, "unit_price": unit or (price // qty if qty else None)}
    if inferred:
        item["qty_inferred"] = True
    if unit and unit * qty != price:
        item["warning"] = "단가 × 수량 ≠ 금액"
    return item


def parse_lines(lines: list[dict]) -> dict:
    result = {
        "store": None, "date": None, "time": None,
        "items": [], "items_sum": 0,
        "total": None, "total_source": None,
        "payment": {"card": None, "cash": None},
        "tendered": None, "change": None, "vat": None, "discount": None,
        "checks": {},
        "lines": [],
    }
    totals = []                       # (우선순위, 줄 번호, 금액, 라벨)
    seen_header = any(classify(_split_line(l["cells"])[0])[0] == "header" for l in lines)
    in_items = not seen_header        # 헤더(품명/수량/금액)가 있으면 그 아래부터 품목
    items_closed = False

    for idx, line in enumerate(lines):
        text = line["text"]
        if result["date"] is None and (m := DATE_RE.search(text)):
            result["date"] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            if (t := TIME_RE.search(text[m.end():])):
                result["time"] = f"{int(t.group(1)):02d}:{t.group(2)}"

        label, nums = _split_line(line["cells"])
        kind, prio = classify(label) if label else (None, None)
        amount = nums[-1] if nums else None

        if kind == "header":
            in_items = True
        elif kind == "total" and amount is not None:
            totals.append((prio, idx, amount, label))
            items_closed = True
        elif kind == "card" and amount is not None:
            result["payment"]["card"] = amount
            items_closed = True
        elif kind == "cash" and amount is not None:
            result["payment"]["cash"] = amount
            items_closed = True
        elif kind == "tendered" and amount is not None:
            result["tendered"] = amount
            items_closed = True
        elif kind == "change" and amount is not None:
            result["change"] = amount
            items_closed = True
        elif kind == "vat":
            if amount is not None and label.replace(" ", "").startswith("부가"):
                result["vat"] = amount
            items_closed = True
        elif kind == "discount" and amount is not None:
            result["discount"] = amount
        elif kind is None and in_items and not items_closed and label and nums \
                and not DATE_RE.search(text) and re.search(r"[가-힣A-Za-z]{1,}", label):
            result["items"].append(_parse_item(label, nums))
            kind = "item"
        elif kind is None and result["store"] is None and label and not nums and idx < 3 \
                and re.search(r"[가-힣]{2,}", label):
            result["store"] = label
            kind = "store"

        result["lines"].append({"text": text, "type": kind or "other", "bbox": line.get("bbox")})

    result["items_sum"] = sum(i["price"] for i in result["items"])

    # ── 총액 결정: 키워드 우선순위 → 결제수단 합 → 받은금액-거스름돈 → 품목 합
    if totals:
        best = min(totals, key=lambda t: (t[0], -t[1]))  # 우선순위가 같으면 아래쪽 줄
        result["total"], result["total_source"] = best[2], best[3]
    elif result["payment"]["card"] or result["payment"]["cash"]:
        result["total"] = (result["payment"]["card"] or 0) + (result["payment"]["cash"] or 0)
        result["total_source"] = "결제수단 합계"
    elif result["tendered"] and result["change"] is not None:
        result["total"] = result["tendered"] - result["change"]
        result["total_source"] = "받은금액 - 거스름돈"
    elif result["items"]:
        result["total"] = result["items_sum"]
        result["total_source"] = "품목 합계"

    # 카드/현금 줄이 없는데 받은금액·거스름돈이 있으면 현금 결제
    if not result["payment"]["card"] and not result["payment"]["cash"] and result["tendered"]:
        if result["change"] is not None:
            result["payment"]["cash"] = result["tendered"] - result["change"]
        elif result["total"]:
            result["payment"]["cash"] = result["total"]

    # ── 교차 검증: 숫자가 서로 맞는지 (틀리면 OCR 오인식 가능성)
    checks = result["checks"]
    if result["total"] is not None and result["items"]:
        expected = result["items_sum"] - (result["discount"] or 0)
        checks["items_sum_matches_total"] = expected == result["total"]
    if result["total"] is not None and (result["payment"]["card"] or result["payment"]["cash"]):
        checks["payment_matches_total"] = \
            (result["payment"]["card"] or 0) + (result["payment"]["cash"] or 0) == result["total"]
    if result["tendered"] and result["change"] is not None and result["total"] is not None:
        checks["change_matches"] = result["tendered"] - result["change"] == result["total"]

    result["final_total"] = result["total"]      # 기존 목록 화면/저장 데이터와 호환
    return result


def parse_receipt(words: list[dict], text: str = "") -> dict:
    return parse_lines(build_lines(words, text))
