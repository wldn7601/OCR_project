"""
영수증 처리 파이프라인: 전처리 → OCR → 파싱.
라우트(웹)와 평가 스크립트가 같은 함수를 쓰도록 한 곳에 모았다.
"""
import time
from pathlib import Path

from services.ocrspace_service import ocr_image
from services.parse_receipt_service import parse_receipt
from services.preprocess_service import preprocess_image


def process_receipt(original_path: Path, preprocessed_path: Path) -> dict:
    """
    반환: {
      "preprocess": 전처리 내역 (기울기, 축소 비율 ...),
      "ocr":        OCR 원본 결과 (텍스트, 단어 좌표, 오류),
      "result":     파싱 결과 (품목, 총액, 결제수단, 날짜, 검증)
      "timing_ms":  단계별 소요 시간
    }
    OCR이 실패하면 result 는 None, ocr["error"] 에 사유가 담긴다.
    """
    t0 = time.time()
    pre_info = preprocess_image(original_path, preprocessed_path)
    t1 = time.time()
    ocr = ocr_image(preprocessed_path)
    t2 = time.time()
    result = parse_receipt(ocr["words"], ocr["text"]) if ocr["ok"] else None
    t3 = time.time()
    return {
        "preprocess": pre_info,
        "ocr": ocr,
        "result": result,
        "timing_ms": {"preprocess": int((t1 - t0) * 1000), "ocr": int((t2 - t1) * 1000),
                      "parse": int((t3 - t2) * 1000)},
    }
