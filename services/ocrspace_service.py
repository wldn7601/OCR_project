"""
OCR.space API 호출.

개선점
  - 무료 플랜 1MB 업로드 한도: 보낼 때만 PNG → JPEG → 축소 순으로 1MB 아래로 맞춘다.
    (받은 좌표는 원래 이미지 좌표로 되돌린다)
  - 실패를 숨기지 않는다: HTTP 오류, IsErroredOnProcessing, 타임아웃을 error 메시지로 돌려준다.
  - 단어별 좌표(TextOverlay)를 받아 온다 → 줄 재구성(금액 파싱)과 결과 시각화에 사용.
"""
import os
import time
from pathlib import Path

import cv2
import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = "https://api.ocr.space/parse/image"
MAX_UPLOAD_BYTES = 1024 * 1024 - 16 * 1024     # 1MB 한도에서 여유분을 뺀 값
TIMEOUT_SEC = 60
RETRIES = 1                                    # 네트워크 오류/5xx 일 때만 재시도


def encode_for_upload(image_path: Path, max_bytes: int = MAX_UPLOAD_BYTES) -> tuple[bytes, str, float]:
    """
    이미지를 max_bytes 이하로 인코딩한다.
    반환: (바이트, 파일 확장자, 축소 비율)  — 축소 비율은 OCR 좌표를 원래 크기로 되돌릴 때 쓴다.
    """
    img = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"이미지를 읽을 수 없습니다: {image_path}")

    scale = 1.0
    current = img
    while True:
        ok, buf = cv2.imencode(".png", current, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        if ok and buf.nbytes <= max_bytes:
            return buf.tobytes(), "png", scale
        for q in (92, 85, 75):
            ok, buf = cv2.imencode(".jpg", current, [cv2.IMWRITE_JPEG_QUALITY, q])
            if ok and buf.nbytes <= max_bytes:
                return buf.tobytes(), "jpg", scale
        scale *= 0.85
        if scale < 0.2:
            raise ValueError("이미지를 1MB 이하로 줄일 수 없습니다.")
        current = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def _extract_words(parsed: dict, scale: float) -> list[dict]:
    words = []
    for line in (parsed.get("TextOverlay") or {}).get("Lines", []):
        for w in line.get("Words", []):
            words.append({
                "text": w["WordText"],
                "left": round(w["Left"] / scale),
                "top": round(w["Top"] / scale),
                "width": round(w["Width"] / scale),
                "height": round(w["Height"] / scale),
            })
    return words


def ocr_image(image_path: Path, language: str = "kor", api_key: str | None = None) -> dict:
    """
    반환 형식:
    {
      "ok": bool, "error": str | None,
      "text": OCR.space ParsedText (원문, 정규화하지 않음),
      "words": [{"text", "left", "top", "width", "height"}],   # image_path 이미지 기준 좌표
      "orientation": "0", "upload": {"bytes", "format", "scale"}, "elapsed_ms": int
    }
    """
    api_key = api_key or os.getenv("OCR_SPACE_API_KEY")
    result = {"ok": False, "error": None, "text": "", "words": [], "orientation": None,
              "upload": None, "elapsed_ms": None}
    if not api_key:
        result["error"] = "OCR_SPACE_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요."
        return result

    data, fmt, scale = encode_for_upload(image_path)
    result["upload"] = {"bytes": len(data), "format": fmt, "scale": round(scale, 3)}

    payload = {
        "apikey": api_key,
        "language": language,
        "isOverlayRequired": True,     # 단어 좌표
        "isTable": True,               # 표(가로줄) 단위로 텍스트 정렬
        "scale": True,
        "detectOrientation": True,     # 90/180도 회전된 사진 대응
        "OCREngine": 2,
        "filetype": fmt.upper(),
    }

    t0 = time.time()
    body = None
    for attempt in range(RETRIES + 1):
        try:
            resp = requests.post(API_URL, files={"file": (f"receipt.{fmt}", data)}, data=payload, timeout=TIMEOUT_SEC)
        except requests.exceptions.RequestException as e:
            result["error"] = f"OCR 서버 연결 실패: {e.__class__.__name__}"
            continue
        if resp.status_code >= 500:
            result["error"] = f"OCR 서버 오류 (HTTP {resp.status_code})"
            continue
        if resp.status_code != 200:
            result["error"] = {
                403: "OCR API 키가 올바르지 않거나 사용 한도를 초과했습니다.",
                413: "이미지 용량이 OCR 서버 한도를 초과했습니다.",
            }.get(resp.status_code, f"OCR 요청 실패 (HTTP {resp.status_code})")
            break
        try:
            body = resp.json()
        except ValueError:
            result["error"] = "OCR 서버 응답을 해석할 수 없습니다."
            break
        result["error"] = None
        break
    result["elapsed_ms"] = int((time.time() - t0) * 1000)

    if body is None:
        return result
    if isinstance(body, str):                       # 한도 초과 등은 JSON 문자열로 온다
        result["error"] = body
        return result
    if body.get("IsErroredOnProcessing"):
        msg = body.get("ErrorMessage") or body.get("ErrorDetails") or "알 수 없는 오류"
        result["error"] = "OCR 처리 실패: " + (" / ".join(msg) if isinstance(msg, list) else str(msg))
        return result

    parsed = (body.get("ParsedResults") or [{}])[0]
    result["text"] = (parsed.get("ParsedText") or "").strip()
    result["words"] = _extract_words(parsed, scale)
    result["orientation"] = parsed.get("TextOrientation")
    if not result["text"]:
        result["error"] = "이미지에서 글자를 찾지 못했습니다."
        return result
    result["ok"] = True
    return result
