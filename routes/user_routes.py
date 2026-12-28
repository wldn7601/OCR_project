import json
from functools import wraps

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, session, url_for

from services import storage_service as storage
from services.receipt_pipeline import process_receipt

user_bp = Blueprint("user", __name__)


def owner_required(view):
    """로그인한 본인(또는 admin)만 접근. 개선 전에는 상세/이미지 URL 을 알면 누구나 볼 수 있었다."""
    @wraps(view)
    def wrapper(user_id, *args, **kwargs):
        current = session.get("user_id")
        if current is None:
            if request.endpoint == "user.delete_image":
                return jsonify({"success": False, "message": "로그인이 필요합니다."}), 401
            flash("로그인이 필요합니다.")
            return redirect(url_for("auth.index"))
        if current != user_id and current != "admin":
            abort(403)
        return view(user_id, *args, **kwargs)
    return wrapper


@user_bp.route("/<user_id>", methods=["GET", "POST"])
@owner_required
def user_page(user_id):
    if request.method == "POST":
        return _handle_upload(user_id)

    receipts = storage.list_receipts(user_id)
    total_spent = sum(r["total"] for r in receipts if r["total"])
    return render_template("user_home.html", user_id=user_id, receipts=receipts, total_spent=total_spent)


def _handle_upload(user_id):
    file = request.files.get("file")
    try:
        data, ext = storage.validate_upload(file)
    except storage.UploadError as e:
        flash(str(e))
        return redirect(url_for("user.user_page", user_id=user_id))

    paths = storage.save_original(user_id, data, ext, file.filename)
    try:
        out = process_receipt(paths["original"], paths["preprocessed"])
    except Exception as e:                     # 전처리 단계의 예상치 못한 오류도 기록만 하고 화면은 유지
        storage.mark_failed(paths, f"처리 중 오류: {e.__class__.__name__}")
        flash(f"{file.filename}: 처리 중 오류가 발생했습니다.")
        return redirect(url_for("user.user_page", user_id=user_id))

    storage.save_results(paths, out)
    if not out["ocr"]["ok"]:
        flash(f"{file.filename}: 인식 실패 — {out['ocr']['error']}")
    else:
        r = out["result"]
        total = f"{r['total']:,}원" if r["total"] else "총액 미인식"
        flash(f"{file.filename}: OCR 완료 — {total}, 품목 {len(r['items'])}개")
    return redirect(url_for("user.user_page", user_id=user_id))


@user_bp.route("/<user_id>/<filename>")
@owner_required
def image_detail(user_id, filename):
    try:
        rdir = storage.result_dir(user_id, filename)
    except FileNotFoundError:
        abort(404)
    if storage.find_image(user_id, "original", filename) is None:
        abort(404)

    meta = storage.read_json(rdir / "meta.json") or {}
    all_json = storage.read_json(rdir / "all.json")
    result = storage.read_json(rdir / "result.json")

    # 개선 전 형식(details 딕셔너리)도 표시할 수 있게 변환
    items = []
    if result:
        if "items" in result:
            items = result["items"]
        else:
            items = [{"name": k, "qty": v.get("qty"), "price": v.get("price")} for k, v in result.get("details", {}).items()]

    result_view = {k: v for k, v in (result or {}).items() if k not in ("lines", "raw_text")}
    return render_template(
        "image_detail.html",
        user_id=user_id,
        filename=filename,
        meta=meta,
        result=result,
        items=items,
        lines=(result or {}).get("lines") or [],
        preprocess=(all_json or {}).get("preprocess"),
        ocr_text=((all_json or {}).get("ocr") or {}).get("text") or (result or {}).get("raw_text"),
        result_json_str=json.dumps(result_view, ensure_ascii=False, indent=2) if result else None,
    )


@user_bp.route("/<user_id>/delete/<filename>", methods=["POST"])
@owner_required
def delete_image(user_id, filename):
    try:
        deleted = storage.delete_receipt(user_id, filename)
    except FileNotFoundError:
        deleted = []
    if not deleted:
        return jsonify({"success": False, "message": "이미 삭제되었거나 존재하지 않는 영수증입니다."}), 404
    return jsonify({"success": True, "message": "삭제되었습니다."})


@user_bp.route("/<user_id>/<category>/<filename>")
@owner_required
def serve_user_image(user_id, category, filename):
    try:
        path = storage.find_image(user_id, category, filename)
    except FileNotFoundError:
        path = None
    if path is None:
        abort(404)
    return send_file(path)
