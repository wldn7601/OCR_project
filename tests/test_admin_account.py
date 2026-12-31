"""관리자 계정을 환경변수(ADMIN_PASSWORD)로 관리하는지 확인."""
import pytest


@pytest.fixture
def ctx(app):
    import main
    from models.models import User, db
    with app.app_context():
        existing = db.session.get(User, "admin")
        if existing:
            db.session.delete(existing)
            db.session.commit()
        yield main, User, db


def test_no_env_creates_no_admin(ctx, monkeypatch):
    main, User, db = ctx
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    main.ensure_admin()
    assert db.session.get(User, "admin") is None


def test_env_creates_admin(ctx, monkeypatch):
    main, User, db = ctx
    monkeypatch.setenv("ADMIN_PASSWORD", "s3cure-pass")
    main.ensure_admin()
    admin = db.session.get(User, "admin")
    assert admin is not None
    assert admin.check_password("s3cure-pass")
    assert not admin.check_password("admin")


def test_env_changes_existing_password(ctx, monkeypatch):
    """이전 버전이 만든 admin/admin 계정도 ADMIN_PASSWORD 로 바꿀 수 있다."""
    main, User, db = ctx
    old = User(user_id="admin", email="admin@example.com")
    old.set_password("admin")
    db.session.add(old)
    db.session.commit()

    monkeypatch.setenv("ADMIN_PASSWORD", "new-password-123")
    main.ensure_admin()
    admin = db.session.get(User, "admin")
    assert admin.check_password("new-password-123")
    assert not admin.check_password("admin")


def test_short_password_is_ignored(ctx, monkeypatch):
    main, User, db = ctx
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    main.ensure_admin()
    assert db.session.get(User, "admin") is None


def test_admin_login_with_env_password(ctx, client, monkeypatch):
    main, User, db = ctx
    monkeypatch.setenv("ADMIN_PASSWORD", "s3cure-pass")
    main.ensure_admin()
    assert client.post("/login", data={"user_id": "admin", "password": "admin"}).status_code == 200   # 실패 → 다시 로그인 화면
    res = client.post("/login", data={"user_id": "admin", "password": "s3cure-pass"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/admin/")


def test_secret_key_is_not_hardcoded():
    import main
    assert main.app.config["SECRET_KEY"] != "dev_secret"
