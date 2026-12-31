from flask import Flask, flash, redirect, request, url_for
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge
from services.storage_service import MAX_UPLOAD_BYTES
from dotenv import load_dotenv
import os
import secrets
from models.models import db, User


app = Flask(__name__, template_folder="templates", static_folder="static")
load_dotenv()
CORS(app)

# SECRET_KEY 는 세션 쿠키 서명 키. 코드에 고정값을 두면 누구나 쿠키를 위조해 admin 으로 로그인할 수 있다.
# 설정이 없으면 실행할 때마다 무작위 키를 만든다 (재시작하면 로그인이 풀린다 → 운영에서는 .env 에 꼭 설정).
_secret = os.getenv("SECRET_KEY")
if not _secret:
    _secret = secrets.token_hex(32)
    print("[WARN] SECRET_KEY 가 없어 임시 키를 생성했습니다. 서버를 재시작하면 로그인이 풀립니다.")
app.config["SECRET_KEY"] = _secret
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///ocr_project.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
# 업로드 용량 제한 (파일 + 폼 여유분). 넘으면 Flask 가 413 을 낸다 → 아래 핸들러가 안내 메시지로 바꾼다.
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 1024 * 1024
db.init_app(app)


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(e):
    flash(f"파일이 너무 큽니다. (최대 {MAX_UPLOAD_BYTES // 1024 // 1024}MB)")
    return redirect(request.referrer or url_for("auth.index"))

from routes.auth_routes import auth_bp
from routes.admin_routes import admin_bp
from routes.user_routes import user_bp
from routes.health_routes import health_bp

app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(user_bp)
app.register_blueprint(health_bp)

def ensure_admin():
    """
    관리자 계정을 환경변수로 관리한다. (코드/README 에 비밀번호를 두지 않는다)
      ADMIN_PASSWORD 있음 → admin 계정이 없으면 만들고, 있으면 비밀번호를 이 값으로 맞춘다 (비밀번호 변경 방법)
      ADMIN_PASSWORD 없음 → admin 계정을 만들지 않는다
    """
    password = os.getenv("ADMIN_PASSWORD")
    admin = db.session.get(User, "admin")
    if not password:
        if admin is None:
            print("[INFO] ADMIN_PASSWORD 가 없어 관리자 계정을 만들지 않았습니다.")
        elif admin.check_password("admin"):   # 이전 버전이 만든 기본 계정이 남아 있는 경우
            print("[WARN] 관리자 비밀번호가 기본값(admin)입니다. .env 에 ADMIN_PASSWORD 를 설정해 변경하세요.")
        return
    if len(password) < 8:
        print("[WARN] ADMIN_PASSWORD 는 8자 이상이어야 합니다. 관리자 계정을 변경하지 않았습니다.")
        return
    if admin is None:
        admin = User(user_id="admin", email=os.getenv("ADMIN_EMAIL", "admin@localhost"))
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        print("[INFO] 관리자 계정을 생성했습니다.")
    elif not admin.check_password(password):
        admin.set_password(password)
        db.session.commit()
        print("[INFO] 관리자 비밀번호를 ADMIN_PASSWORD 값으로 변경했습니다.")


with app.app_context():
    db.create_all()
    ensure_admin()


if __name__ == "__main__":

    # gunicorn --bind 0.0.0.0:8000 main:app --daemo
    # :포트번호 .py파일의 이름:flask 객체이름 --deamon

    # 가상 환경에서 pip install gevent
    # gunicorn에서 멀티 쓰레드 : 기본적으로 sync worker
    # gevent : async로 변경
    # connections : worker가 최대 동시 접속
    # gunicorn --worker-class gevent --worker 3 --worker-connections 1000 --bind 0.0.0.0:8000 main:app

    
    # systemd 서비스 등록
    # Gunicorn을 시스템 서비스로 실행하려면 다음 파일을 생성합니다.
    # $ sudo nano /etc/systemd/system/[원하는 이름].service

    # [[원하는 이름].service]
    # [Unit]
    # Description=Gunicorn Flask Application
    # After=network.target

    # [Service]
    # User=ubuntu
    # Group=ubuntu
    # WorkingDirectory=/home/ubuntu/OCR_Project/myapp
    # Environment="PATH=/home/ubuntu/OCR_Project/venv312/bin"
    # ExecStart=/home/ubuntu/OCR_Project/venv312/bin/gunicorn --worker-class gevent --workers 9 --bind 0.0.0.0:8000 --worker-connections 1000 main:app

    # [Install]
    # WantedBy=multi-user.target


    # ps aux | grep gunicorn
    # 실행 중인 gunicorn 보기

    # 디버그 모드는 브라우저에서 서버 코드를 실행할 수 있는 디버거를 켠다.
    # 0.0.0.0(외부 접속 허용)과 함께 켜면 위험하므로 기본은 끄고, 필요할 때만 FLASK_DEBUG=1 로 켠다.
    debug = os.getenv("FLASK_DEBUG") == "1"
    app.run(host="0.0.0.0", port=5000, debug=debug)
