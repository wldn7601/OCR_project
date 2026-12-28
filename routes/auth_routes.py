import re

from flask import Blueprint, render_template, request, redirect, url_for, session
from models.models import db, User


auth_bp = Blueprint("auth", __name__)

@auth_bp.route("/", methods=["GET"])
def index():
    return render_template("index.html")

# 아이디가 URL(/<user_id>)과 저장 폴더 이름(images/<user_id>)으로 그대로 쓰이므로 형식을 제한한다.
USER_ID_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")
# 다른 라우트와 겹치는 아이디 (예: 'health' 로 가입하면 /health 헬스체크가 보임)
RESERVED_IDS = {"admin", "health", "login", "logout", "signup", "static", "favicon.ico"}


@auth_bp.route("/signup", methods=["POST"])
def signup():
    user_id = (request.form.get("user_id") or "").strip()
    email = (request.form.get("email") or "").strip()
    password = request.form.get("password") or ""

    if not USER_ID_RE.match(user_id):
        return render_template("index.html", error="ID는 영문, 숫자, _ 로 3~30자여야 합니다.")
    if user_id.lower() in RESERVED_IDS:
        return render_template("index.html", error="사용할 수 없는 ID입니다.")
    if not email or "@" not in email:
        return render_template("index.html", error="올바른 이메일을 입력해주세요.")
    if len(password) < 3:
        return render_template("index.html", error="비밀번호는 3자 이상이어야 합니다.")

    if User.query.filter_by(user_id=user_id).first():
        return render_template("index.html", error="이미 존재하는 ID입니다.")

    new_user = User(user_id=user_id, email=email)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()
    return render_template("index.html", success="회원가입이 완료되었습니다. 로그인해주세요.")

@auth_bp.route("/login", methods=["POST"])
def login():
    user_id = request.form.get("user_id")
    password = request.form.get("password")

    if not user_id or not password:
        return render_template("index.html", error="ID와 비밀번호를 모두 입력해주세요.")

    user = User.query.filter_by(user_id=user_id).first()
    if user is None:
        return render_template("index.html", error="존재하지 않는 사용자입니다. 회원가입을 진행해주세요.")
    if not user.check_password(password):
        return render_template("index.html", error="비밀번호가 올바르지 않습니다.")

    session["user_id"] = user_id

    if user_id == "admin":
        return redirect(url_for("admin.admin_page"))
    return redirect(url_for("user.user_page", user_id=user_id))

@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.index"))
