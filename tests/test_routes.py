"""
저장 방식 / 접근 권한 / 업로드 흐름 테스트.
OCR API 대신 가짜 파이프라인을 써서 네트워크 없이 돈다.
"""
import pytest

from conftest import login, make_image_bytes, upload
from services import storage_service as storage


def fake_process(ok=True):
    def _process(original, preprocessed):
        preprocessed.write_bytes(original.read_bytes())
        result = {"items": [{"name": "우유", "qty": 1, "price": 1000}], "total": 1000, "final_total": 1000,
                  "date": "2026-12-28", "store": "테스트마트", "payment": {"card": 1000, "cash": None},
                  "checks": {}, "lines": []}
        ocr = {"ok": ok, "error": None if ok else "이미지 용량이 OCR 서버 한도를 초과했습니다.",
               "text": "우유 1 1,000", "words": [], "orientation": "0", "upload": None, "elapsed_ms": 1}
        return {"preprocess": {"skew_angle": 0}, "ocr": ocr, "result": result if ok else None,
                "timing_ms": {"preprocess": 1, "ocr": 1, "parse": 1}}
    return _process


@pytest.fixture
def fake_pipeline(monkeypatch):
    import routes.user_routes as ur
    monkeypatch.setattr(ur, "process_receipt", fake_process(True))


# ─────────────────────────────────────────────
# 저장 방식
# ─────────────────────────────────────────────
def test_korean_filename_upload(client, fake_pipeline):
    """개선 전: secure_filename('영수증.jpg') == 'jpg' → 500 오류."""
    login(client, "aaa")
    res = upload(client, "aaa", "영수증.jpg", make_image_bytes())
    assert res.status_code == 302
    receipts = storage.list_receipts("aaa")
    assert len(receipts) == 1
    assert receipts[0]["display_name"] == "영수증.jpg"
    assert receipts[0]["total"] == 1000

    # 목록 화면과 상세 화면이 실제로 그려지는지
    page = client.get("/aaa")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "테스트마트" in html and "1,000 원" in html
    detail = client.get(f"/aaa/{receipts[0]['filename']}")
    assert detail.status_code == 200 and "우유" in detail.get_data(as_text=True)
    assert client.get(f"/aaa/preprocessed/{receipts[0]['filename']}").status_code == 200


def test_same_filename_does_not_overwrite(client, fake_pipeline):
    login(client, "aaa")
    upload(client, "aaa", "receipt.jpg", make_image_bytes())
    upload(client, "aaa", "receipt.jpg", make_image_bytes())
    assert len(storage.list_receipts("aaa")) == 2


def test_fake_image_is_rejected(client, fake_pipeline):
    login(client, "aaa")
    res = upload(client, "aaa", "virus.jpg", b"MZ\x90\x00 not really a jpeg")
    assert res.status_code == 302
    assert storage.list_receipts("aaa") == []
    with client.session_transaction() as s:
        assert "읽을 수 없습니다" in s["_flashes"][0][1]


def test_wrong_extension_is_rejected(client, fake_pipeline):
    login(client, "aaa")
    upload(client, "aaa", "receipt.gif", make_image_bytes())
    assert storage.list_receipts("aaa") == []


def test_ocr_failure_is_recorded(client, monkeypatch):
    """개선 전: OCR 실패(413 등)도 'OCR 완료'로 표시되고 빈 결과가 저장되었다."""
    import routes.user_routes as ur
    monkeypatch.setattr(ur, "process_receipt", fake_process(False))
    login(client, "aaa")
    upload(client, "aaa", "big.jpg", make_image_bytes())
    r = storage.list_receipts("aaa")[0]
    assert r["status"] == "failed" and "한도" in r["error"]
    with client.session_transaction() as s:
        assert "인식 실패" in s["_flashes"][0][1]


def test_delete_removes_all_files(client, fake_pipeline):
    login(client, "aaa")
    upload(client, "aaa", "a.jpg", make_image_bytes())
    fn = storage.list_receipts("aaa")[0]["filename"]
    res = client.post(f"/aaa/delete/{fn}")
    assert res.get_json()["success"] is True
    assert storage.list_receipts("aaa") == []
    assert not any((storage.IMAGES_DIR / "aaa").rglob("*.*"))
    assert not any((storage.RESULTS_DIR / "aaa").iterdir())


def test_legacy_layout_still_listed(client):
    """개선 전 형식(원래 파일명 + details 딕셔너리)도 목록/상세에서 보인다."""
    orig = storage.IMAGES_DIR / "aaa" / "original"
    orig.mkdir(parents=True)
    (orig / "old.jpg").write_bytes(make_image_bytes())
    rdir = storage.RESULTS_DIR / "aaa" / "old"
    rdir.mkdir(parents=True)
    (rdir / "result.json").write_text('{"details": {"우유": {"qty": 1, "price": 900}}, "final_total": 900}', encoding="utf-8")
    login(client, "aaa")
    assert storage.list_receipts("aaa")[0]["total"] == 900
    page = client.get("/aaa/old.jpg").get_data(as_text=True)
    assert "우유" in page and "900" in page


# ─────────────────────────────────────────────
# 접근 권한
# ─────────────────────────────────────────────
def test_not_logged_in_redirects(client):
    """개선 전: session['user_id'] KeyError → 500."""
    assert client.get("/aaa").status_code == 302


def test_other_user_cannot_view_images(client, fake_pipeline):
    """개선 전: 이미지/상세 URL 을 알면 로그인 없이도, 다른 사용자도 볼 수 있었다."""
    login(client, "aaa")
    upload(client, "aaa", "a.jpg", make_image_bytes())
    fn = storage.list_receipts("aaa")[0]["filename"]
    client.get("/logout")

    assert client.get(f"/aaa/original/{fn}").status_code == 302      # 비로그인
    login(client, "bbb")
    assert client.get(f"/aaa/original/{fn}").status_code == 403      # 다른 사용자
    assert client.get(f"/aaa/{fn}").status_code == 403
    assert client.post(f"/aaa/delete/{fn}").status_code == 403


def test_path_traversal_blocked(client):
    login(client, "aaa")
    assert client.get("/aaa/original/..%2F..%2Fmain.py").status_code == 404
    assert client.get("/aaa/original/.env").status_code == 404


# ─────────────────────────────────────────────
# 회원가입 검증
# ─────────────────────────────────────────────
@pytest.mark.parametrize("user_id", ["health", "admin", "login", "", "a", "../x", "공백 있음"])
def test_invalid_signup_ids(client, user_id):
    from models.models import User
    client.post("/signup", data={"user_id": user_id, "email": "x@x.com", "password": "pass"})
    with client.application.app_context():
        assert User.query.filter_by(user_id=user_id).first() is None or user_id == "admin"


def test_valid_signup(client):
    from models.models import User
    client.post("/signup", data={"user_id": "new_user1", "email": "n@x.com", "password": "pass"})
    with client.application.app_context():
        from models.models import db
        assert db.session.get(User, "new_user1") is not None
