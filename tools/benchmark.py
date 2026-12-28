"""
업로드 → 결과 레이턴시 + 정확도 벤치마크.

실행 중인 서버에 실제로 로그인/업로드해서 사용자가 겪는 시간을 잰다.
  1) POST /<user>     업로드 요청 ~ 응답(리다이렉트)까지  = 서버 처리 전체 (검증, 저장, 전처리, OCR, 파싱)
  2) GET  /<user>     결과 목록 화면 로드
  사용자 체감 시간 = 1 + 2
단계별 시간(전처리/OCR/파싱)은 서버가 results/<user>/<id>/all.json 에 기록한 값을 읽는다.

  python tools/benchmark.py --user aaa --password aaa [--base http://localhost:5000] [--keep]

업로드한 영수증은 끝나면 삭제한다 (--keep 이면 남김). 영수증 1장당 OCR API 1회 호출.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from evaluate import FIXTURES, score  # noqa: E402
from services import storage_service as storage  # noqa: E402


def stats(values):
    v = sorted(values)
    if not v:
        return {}
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    return {"mean": round(statistics.mean(v)), "median": round(statistics.median(v)), "p95": p95,
            "min": v[0], "max": v[-1], "stdev": round(statistics.pstdev(v))}


def newest_receipt(user, before: set):
    for r in storage.list_receipts(user):
        if r["filename"] not in before:
            return r
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:5000")
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--keep", action="store_true", help="업로드한 영수증을 지우지 않음")
    ap.add_argument("--out", help="결과 JSON 저장 경로")
    args = ap.parse_args()

    s = requests.Session()
    r = s.post(f"{args.base}/login", data={"user_id": args.user, "password": args.password}, allow_redirects=False)
    if r.status_code != 302 or "/login" in r.headers.get("Location", ""):
        sys.exit("로그인 실패")

    rows = []
    images = sorted(FIXTURES.glob("*.jpg"))
    for img in images:
        truth = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))
        before = {x["filename"] for x in storage.list_receipts(args.user)}

        t0 = time.perf_counter()
        with open(img, "rb") as f:
            up = s.post(f"{args.base}/{args.user}", files={"file": (img.name, f, "image/jpeg")},
                        allow_redirects=False, timeout=180)
        t1 = time.perf_counter()
        page = s.get(f"{args.base}/{args.user}", timeout=30)
        t2 = time.perf_counter()

        rec = newest_receipt(args.user, before)
        rdir = storage.result_dir(args.user, rec["filename"]) if rec else None
        all_json = storage.read_json(rdir / "all.json") if rdir else None
        result = storage.read_json(rdir / "result.json") if rdir else None
        timing = (all_json or {}).get("timing_ms", {})
        upload_ms = round((t1 - t0) * 1000)

        pred = {
            "items": [{"name": i["name"], "qty": i["qty"], "price": i["price"]} for i in (result or {}).get("items", [])],
            "total": (result or {}).get("total"),
            "payment": (result or {}).get("payment", {}),
            "date": (result or {}).get("date"),
        }
        sc = score(pred, truth)
        row = {
            "receipt": img.stem,
            "file_kb": img.stat().st_size // 1024,
            "http_status": up.status_code,
            "status": rec["status"] if rec else "missing",
            "error": rec["error"] if rec else "업로드 결과 없음",
            "upload_ms": upload_ms,                                  # 서버 처리 전체
            "page_ms": round((t2 - t1) * 1000),                       # 결과 화면 로드
            "e2e_ms": round((t2 - t0) * 1000),                        # 사용자 체감
            "preprocess_ms": timing.get("preprocess"),
            "ocr_ms": timing.get("ocr"),
            "parse_ms": timing.get("parse"),
            "other_ms": upload_ms - sum(timing.get(k, 0) for k in ("preprocess", "ocr", "parse")) if timing else None,
            **sc,
            "pred_total": pred["total"], "truth_total": truth["total"],
            "filename": rec["filename"] if rec else None,
        }
        rows.append(row)
        print(f"{img.stem:24s} {row['e2e_ms']:6d}ms (전처리 {row['preprocess_ms']}, OCR {row['ocr_ms']}, "
              f"파싱 {row['parse_ms']}, 기타 {row['other_ms']})  총액 {'O' if sc['total_ok'] else 'X'} "
              f"품목 {sc['items_exact']}/{sc['items_truth']}  {row['status']}")

    if not args.keep:
        for row in rows:
            if row["filename"]:
                s.post(f"{args.base}/{args.user}/delete/{row['filename']}")

    ok = [r for r in rows if r["status"] == "done"]
    latency = {k: stats([r[k] for r in ok if r[k] is not None])
               for k in ("e2e_ms", "upload_ms", "page_ms", "preprocess_ms", "ocr_ms", "parse_ms", "other_ms")}
    n = len(rows)
    accuracy = {
        "receipts": n,
        "success_rate": len(ok) / n,
        "total_accuracy": sum(r["total_ok"] for r in rows) / n,
        "item_accuracy": sum(r["items_exact"] for r in rows) / sum(r["items_truth"] for r in rows),
        "item_price_found": sum(r["items_found"] for r in rows) / sum(r["items_truth"] for r in rows),
        "payment_accuracy": sum(r["payment_ok"] for r in rows) / n,
        "date_accuracy": sum(r["date_ok"] for r in rows) / n,
        "false_items": sum(len(r["false_items"]) for r in rows),
    }

    print("\n레이턴시 (ms, 성공 %d건)" % len(ok))
    print(f"{'구간':14s} {'평균':>7s} {'중앙값':>7s} {'p95':>7s} {'최소':>7s} {'최대':>7s}")
    names = {"e2e_ms": "체감 전체", "upload_ms": "서버 처리", "page_ms": "결과화면", "preprocess_ms": " └ 전처리",
             "ocr_ms": " └ OCR API", "parse_ms": " └ 파싱", "other_ms": " └ 기타(저장 등)"}
    for k, v in latency.items():
        if v:
            print(f"{names[k]:14s} {v['mean']:7d} {v['median']:7d} {v['p95']:7d} {v['min']:7d} {v['max']:7d}")
    print("\n정확도: 총액 {total_accuracy:.0%} | 품목 {item_accuracy:.0%} (품목명 인식 {item_price_found:.0%}) | "
          "결제수단 {payment_accuracy:.0%} | 날짜 {date_accuracy:.0%} | 처리 성공 {success_rate:.0%} | 가짜 품목 {false_items}개"
          .format(**accuracy))

    if args.out:
        Path(args.out).write_text(json.dumps({"latency": latency, "accuracy": accuracy, "rows": rows},
                                             ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
