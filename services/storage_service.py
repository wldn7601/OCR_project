"""
영수증 이미지/결과 저장.

개선 전 문제
  - secure_filename('영수증.jpg') == 'jpg'  → 확장자가 사라져 500 오류, 쓰레기 파일이 남음
  - 같은 이름으로 올리면 이전 영수증을 덮어씀
  - 확장자만 보고 판단 (실제 이미지인지 확인 안 함), 용량 제한 없음
  - 전처리 파일을 original 폴더에 만든 뒤 옮기는 구조 → 중간에 실패하면 목록에 쓰레기 파일이 보임

개선 후 구조 (docker-compose 의 images/, results/ 볼륨 구조는 그대로 유지)
  images/<user>/original/<id>.jpg        업로드 원본 (바이트 그대로 보관)
  images/<user>/preprocessed/<id>.png    전처리 결과 (무손실 PNG)
  results/<user>/<id>/meta.json          원래 파일명, 업로드 시각, 처리 상태/오류
  results/<user>/<id>/all.json           전처리 내역 + OCR 원본(텍스트, 단어 좌표)
  results/<user>/<id>/result.json        파싱 결과(품목, 총액, 결제수단 ...)
  <id> = 20261228_153012_a1b2c3d4  (업로드 시각 + 랜덤 → 충돌 없음, 시간순 정렬 가능)

개선 전 형식(원래 파일명 그대로 저장)으로 올린 영수증도 목록/상세/삭제가 그대로 동작한다.
"""
import json
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
IMAGES_DIR = BASE_DIR / "images"
RESULTS_DIR = BASE_DIR / "results"

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024          # 휴대폰 원본 사진도 충분히 받도록 15MB
MIN_IMAGE_SIDE = 200                         # 이보다 작으면 글자를 읽을 수 없음
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{8}$")
_SAFE_NAME_RE = re.compile(r"^[^/\\\x00]+$")


class UploadError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 업로드 오류."""


# ─────────────────────────────────────────────
# 경로
# ─────────────────────────────────────────────
def _user_dirs(user_id: str) -> dict:
    base = IMAGES_DIR / user_id
    return {"original": base / "original", "preprocessed": base / "preprocessed", "results": RESULTS_DIR / user_id}


def _check_name(name: str) -> str:
    """URL 로 들어온 파일명/ID 검증 (경로 이동 방지)."""
    if not name or not _SAFE_NAME_RE.match(name) or name in (".", "..") or name.startswith("."):
        raise FileNotFoundError(name)
    return name


def find_image(user_id: str, category: str, filename: str) -> Path | None:
    """원본/전처리 이미지 파일 찾기. 전처리는 확장자가 다를 수 있어(.png) stem 으로 찾는다."""
    if category not in ("original", "preprocessed"):
        return None
    folder = _user_dirs(user_id)[category]
    filename = _check_name(filename)
    exact = folder / filename
    if exact.is_file():
        return exact
    stem = Path(filename).stem
    for suffix in IMAGE_SUFFIXES:
        p = folder / f"{stem}{suffix}"
        if p.is_file():
            return p
    return None


def result_dir(user_id: str, filename: str) -> Path:
    return _user_dirs(user_id)["results"] / Path(_check_name(filename)).stem


# ─────────────────────────────────────────────
# 업로드
# ─────────────────────────────────────────────
def validate_upload(file_storage) -> tuple[bytes, str]:
    """업로드 파일 검증 → (바이트, 정규화된 확장자). 실패하면 UploadError."""
    if file_storage is None or not file_storage.filename:
        raise UploadError("파일을 선택해주세요.")
    name = file_storage.filename
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadError("JPG, PNG 이미지만 업로드할 수 있습니다.")

    data = file_storage.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(f"파일이 너무 큽니다. (최대 {MAX_UPLOAD_BYTES // 1024 // 1024}MB)")
    if not data:
        raise UploadError("빈 파일입니다.")

    # 확장자만 바꾼 파일을 막기 위해 실제로 디코딩해 본다
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise UploadError("이미지 파일을 읽을 수 없습니다. 손상되었거나 이미지가 아닌 파일입니다.")
    if min(img.shape[:2]) < MIN_IMAGE_SIDE:
        raise UploadError(f"이미지가 너무 작습니다. (가로·세로 {MIN_IMAGE_SIDE}px 이상)")
    return data, ("jpg" if ext == "jpeg" else ext)


def new_receipt_id() -> str:
    return f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"


def save_original(user_id: str, data: bytes, ext: str, original_name: str) -> dict:
    """원본 저장 + meta.json 생성. 반환: 이 영수증의 경로 정보."""
    dirs = _user_dirs(user_id)
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)

    rid = new_receipt_id()
    original = dirs["original"] / f"{rid}.{ext}"
    original.write_bytes(data)
    rdir = dirs["results"] / rid
    rdir.mkdir(parents=True, exist_ok=True)
    _write_json(rdir / "meta.json", {
        "id": rid,
        "original_name": Path(original_name).name[:200],
        "uploaded_at": datetime.now().isoformat(timespec="seconds"),
        "size_bytes": len(data),
        "status": "processing",
    })
    return {"id": rid, "filename": original.name, "original": original,
            "preprocessed": dirs["preprocessed"] / f"{rid}.png", "result_dir": rdir}


def save_results(paths: dict, pipeline_out: dict) -> None:
    """파이프라인 결과 저장. OCR 실패도 기록해서 사용자가 이유를 볼 수 있게 한다."""
    rdir = paths["result_dir"]
    ocr = pipeline_out["ocr"]
    _write_json(rdir / "all.json", {
        "preprocess": pipeline_out["preprocess"],
        "timing_ms": pipeline_out["timing_ms"],
        "ocr": {k: ocr[k] for k in ("text", "words", "orientation", "upload", "elapsed_ms", "error")},
    })
    if pipeline_out["result"] is not None:
        _write_json(rdir / "result.json", pipeline_out["result"])
    meta = read_json(rdir / "meta.json") or {}
    meta["status"] = "done" if ocr["ok"] else "failed"
    meta["error"] = ocr.get("error")
    _write_json(rdir / "meta.json", meta)


def mark_failed(paths: dict, message: str) -> None:
    meta = read_json(paths["result_dir"] / "meta.json") or {}
    meta.update({"status": "failed", "error": message})
    _write_json(paths["result_dir"] / "meta.json", meta)


# ─────────────────────────────────────────────
# 조회 / 삭제
# ─────────────────────────────────────────────
def list_receipts(user_id: str) -> list[dict]:
    dirs = _user_dirs(user_id)
    if not dirs["original"].exists():
        return []
    receipts = []
    for img in dirs["original"].iterdir():
        if img.suffix.lower() not in IMAGE_SUFFIXES or img.name.startswith("preprocessed_"):
            continue
        rdir = dirs["results"] / img.stem
        meta = read_json(rdir / "meta.json") or {}
        result = read_json(rdir / "result.json") or {}
        total = result.get("final_total")
        receipts.append({
            "filename": img.name,
            "display_name": meta.get("original_name") or img.name,
            "uploaded_at": meta.get("uploaded_at") or datetime.fromtimestamp(img.stat().st_mtime).isoformat(timespec="seconds"),
            "date": result.get("date"),
            "store": result.get("store"),
            "total": total if isinstance(total, (int, float)) else None,
            "status": meta.get("status") or ("done" if result else "failed"),
            "error": meta.get("error"),
        })
    receipts.sort(key=lambda r: r["uploaded_at"], reverse=True)
    return receipts


def delete_receipt(user_id: str, filename: str) -> list[str]:
    deleted = []
    for category in ("original", "preprocessed"):
        p = find_image(user_id, category, filename)
        if p:
            p.unlink()
            deleted.append(str(p))
    # 개선 전 버전이 original 폴더에 남긴 중간 파일
    legacy_tmp = _user_dirs(user_id)["original"] / f"preprocessed_{_check_name(filename)}"
    if legacy_tmp.exists():
        legacy_tmp.unlink()
        deleted.append(str(legacy_tmp))
    rdir = result_dir(user_id, filename)
    if rdir.exists():
        shutil.rmtree(rdir)
        deleted.append(str(rdir))
    return deleted


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)          # 쓰는 도중 실패해도 깨진 JSON 이 남지 않도록 원자적 교체
