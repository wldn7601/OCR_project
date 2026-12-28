import io
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 실제 DB(instance/ocr_project.db)를 건드리지 않도록 import 전에 메모리 DB 지정
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("SECRET_KEY", "test")


@pytest.fixture
def app(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "IMAGES_DIR", tmp_path / "images")
    monkeypatch.setattr(storage_service, "RESULTS_DIR", tmp_path / "results")

    import main
    from models.models import User, db
    main.app.config.update(TESTING=True)
    with main.app.app_context():
        for uid in ("aaa", "bbb"):
            if not db.session.get(User, uid):
                u = User(user_id=uid, email=f"{uid}@example.com")
                u.set_password(uid)
                db.session.add(u)
        db.session.commit()
    return main.app


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, user_id):
    return client.post("/login", data={"user_id": user_id, "password": user_id})


def make_image_bytes(ext=".jpg", size=(600, 400)) -> bytes:
    img = np.full((size[0], size[1], 3), 255, np.uint8)
    cv2.putText(img, "TEST 1,000", (30, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 3)
    ok, buf = cv2.imencode(ext, img)
    return buf.tobytes()


def upload(client, user_id, filename, data):
    return client.post(f"/{user_id}", data={"file": (io.BytesIO(data), filename)},
                       content_type="multipart/form-data")
