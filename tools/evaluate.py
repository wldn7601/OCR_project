"""
영수증 OCR 파이프라인 평가 스크립트.

tests/fixtures/receipts/*.jpg 를 파이프라인에 넣고, 같은 이름의 .json(정답)과 비교한다.

  # 현재 코드 평가
  python tools/evaluate.py
  # 개선 전 코드 평가 (git 태그에서 services/ 를 꺼내 별도 폴더에 둔 뒤)
  python tools/evaluate.py --legacy /path/to/legacy   # legacy/services/*.py

OCR.space API를 영수증 1장당 1회 호출한다.
"""
import argparse
import importlib
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "receipts"
SAVE_OCR_DIR = None


def _key(name: str) -> str:
    return "".join(name.split()).lower()


# ─────────────────────────────────────────────
# 파이프라인 어댑터: 결과를 공통 형식으로 맞춘다
#   {"items": [{"name","qty","price"}], "total", "payment": {"card","cash"}, "date", "error"}
# ─────────────────────────────────────────────
def run_legacy(img: Path, work: Path) -> dict:
    pre = importlib.import_module("services.preprocess_service")
    ocr = importlib.import_module("services.ocrspace_service")
    parse = importlib.import_module("services.parse_receipt_service")

    src = work / img.name
    shutil.copy(img, src)
    pre_path = pre.preprocess_image(src)
    ocr_result = ocr.ocr_space_api_json(pre_path)
    text = parse.normalize_text(ocr_result.get("raw_text", ""))
    r = parse.extract_amounts(text)
    return {
        "items": [{"name": n, "qty": v["qty"], "price": v["price"]} for n, v in r["details"].items()],
        "total": r.get("final_total"),
        "payment": {"card": r.get("신용카드"), "cash": r.get("현금")},
        "date": None,
        "error": None if text else "OCR 결과 없음",
        "preprocessed": pre_path,
    }


def run_current(img: Path, work: Path) -> dict:
    pipeline = importlib.import_module("services.receipt_pipeline")
    pre_path = work / f"{img.stem}_pre.png"
    out = pipeline.process_receipt(img, pre_path)
    if SAVE_OCR_DIR:  # 오프라인 단위 테스트용으로 OCR 응답을 저장
        SAVE_OCR_DIR.mkdir(parents=True, exist_ok=True)
        (SAVE_OCR_DIR / f"{img.stem}.json").write_text(
            json.dumps({"text": out["ocr"]["text"], "words": out["ocr"]["words"]}, ensure_ascii=False),
            encoding="utf-8")
    r = out["result"] or {"items": [], "total": None, "payment": {}, "date": None}
    return {
        "items": [{"name": i["name"], "qty": i["qty"], "price": i["price"]} for i in r["items"]],
        "total": r.get("total"),
        "payment": r.get("payment", {}),
        "date": r.get("date"),
        "error": out["ocr"].get("error"),
        "preprocessed": pre_path,
    }


# ─────────────────────────────────────────────
# 채점
# ─────────────────────────────────────────────
def score(pred: dict, truth: dict) -> dict:
    truth_items = {_key(i["name"]): i for i in truth["items"]}
    pred_items = {_key(i["name"]): i for i in pred["items"]}
    found = [k for k in truth_items if k in pred_items]
    exact = [k for k in found
             if pred_items[k]["price"] == truth_items[k]["price"] and pred_items[k]["qty"] == truth_items[k]["qty"]]
    false_items = [k for k in pred_items if k not in truth_items]
    pay_ok = all(pred["payment"].get(k) == truth["payment"].get(k) for k in ("card", "cash"))
    return {
        "total_ok": pred["total"] == truth["total"],
        "items_found": len(found),
        "items_exact": len(exact),
        "items_truth": len(truth_items),
        "false_items": false_items,
        "payment_ok": pay_ok,
        "date_ok": pred["date"] == truth["date"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy", help="개선 전 services/ 가 들어 있는 폴더 (그 폴더를 import 경로로 사용)")
    ap.add_argument("--out", help="결과 JSON 저장 경로")
    ap.add_argument("--save-ocr", help="OCR 응답(텍스트+단어 좌표)을 저장할 폴더 (단위 테스트 픽스처용)")
    args = ap.parse_args()
    global SAVE_OCR_DIR
    SAVE_OCR_DIR = Path(args.save_ocr) if args.save_ocr else None

    sys.path.insert(0, str(Path(args.legacy).resolve() if args.legacy else ROOT))
    runner = run_legacy if args.legacy else run_current
    label = "legacy" if args.legacy else "current"

    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for img in sorted(FIXTURES.glob("*.jpg")):
            truth = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))
            t0 = time.time()
            try:
                pred = runner(img, Path(tmp))
            except Exception as e:  # 파이프라인이 터져도 평가는 계속
                pred = {"items": [], "total": None, "payment": {}, "date": None, "error": repr(e)}
            elapsed = time.time() - t0
            s = score(pred, truth)
            s.update({"receipt": img.stem, "seconds": round(elapsed, 1), "error": pred.get("error"),
                      "pred_total": pred["total"], "truth_total": truth["total"]})
            rows.append(s)
            print(f"[{label}] {img.stem:22s} total {'O' if s['total_ok'] else 'X'} "
                  f"({pred['total']} / {truth['total']})  items {s['items_exact']}/{s['items_truth']} "
                  f"pay {'O' if s['payment_ok'] else 'X'}  date {'O' if s['date_ok'] else 'X'}  "
                  f"{elapsed:.1f}s  {('ERR: ' + str(pred.get('error'))) if pred.get('error') else ''}")

    n = len(rows)
    summary = {
        "pipeline": label,
        "total_accuracy": sum(r["total_ok"] for r in rows) / n,
        "item_accuracy": sum(r["items_exact"] for r in rows) / sum(r["items_truth"] for r in rows),
        "payment_accuracy": sum(r["payment_ok"] for r in rows) / n,
        "date_accuracy": sum(r["date_ok"] for r in rows) / n,
        "rows": rows,
    }
    print(f"\n[{label}] 총액 {summary['total_accuracy']:.0%} | 품목 {summary['item_accuracy']:.0%} | "
          f"결제수단 {summary['payment_accuracy']:.0%} | 날짜 {summary['date_accuracy']:.0%}")
    if args.out:
        Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
