# 🧾 Receipt OCR

**휴대폰으로 찍은 영수증 사진에서 품목, 총액, 결제수단, 날짜를 자동으로 뽑아 지출 내역으로 정리하는 웹 서비스**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-4.12-5C3EE8?logo=opencv&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/tests-64%20passed-brightgreen)

> 개인 프로젝트 · 2025.11 개발, 2026.12 개선 · 웹 서비스 개발, 컨테이너 구성, CI/CD 구축, 도메인·HTTPS 연결

| 영수증 목록 | 인식 결과 |
|:---:|:---:|
| <img src="docs/images/screen_list.png" width="420"> | <img src="docs/images/screen_detail_top.png" width="420"> |

### 한눈에 보기

합성 영수증 20장 기준입니다. 휴대폰 사진 수준의 기울기, 그림자, 노이즈를 포함하고, 4장은 3024×4032 원본 크기입니다.

| 지표 | 개선 전 (v1.0) | 개선 후 |
|---|:---:|:---:|
| 총액 인식 | 35% (7/20) | **100%** (20/20) |
| 품목 인식 (이름·수량·가격 일치) | 2% (2/84) | **95%** (80/84) |
| 결제수단 인식 | 25% | **100%** |
| 처리 성공률 | 80% | **100%** |
| 업로드 → 결과 화면 | — | 평균 **2.5초** / 최대 3.1초 |

---

## 목차

- [프로젝트 소개](#프로젝트-소개)
- [주요 기능](#주요-기능)
- [동작 구조](#동작-구조)
- [기술 스택](#기술-스택)
- [성능 개선 과정](#성능-개선-과정)
- [트러블슈팅](#트러블슈팅)
- [시작하기](#시작하기)
- [테스트와 평가](#테스트와-평가)
- [프로젝트 구조](#프로젝트-구조)
- [배포](#배포)
- [한계와 다음 단계](#한계와-다음-단계)

---

## 프로젝트 소개

영수증을 보고 가계부에 금액을 옮겨 적는 일을 사진 한 장으로 끝내는 것이 목표입니다.

하지만 실제 영수증 사진은 OCR에 불리합니다.

- **사진 품질**: 비스듬히 찍혀 기울고, 그림자가 지고, 감열지 글씨가 바래 있습니다.
- **OCR 결과의 형태**: 결과는 줄 단위 텍스트일 뿐이라 어느 숫자가 총액인지 알 수 없습니다.
- **헷갈리는 숫자**: 받은금액, 거스름돈, 부가세, 카드번호처럼 금액처럼 보이는 숫자가 많습니다.

그래서 이 프로젝트는 **OCR 앞단의 이미지 전처리**와 **OCR 뒷단의 구조화(파싱)** 에 집중했습니다.

## 주요 기능

**사용자**
- 영수증 업로드 (JPG/PNG, 최대 15MB, 휴대폰 원본 사진 그대로 가능)
- 자동 인식: 가게 이름, 날짜·시간, 품목(단가·수량·금액), 총액, 카드/현금, 부가세, 거스름돈
- 교차 검증 배지: 품목 합계 = 총액, 결제 금액 = 총액, 받은금액 − 거스름돈 = 총액
- 원본 / 전처리 / 인식 결과 시각화를 나란히 비교
- 누적 지출 합계, 영수증 삭제

**관리자**
- 사용자 목록, 사용자별 업로드 내역과 지출 확인, 사용자 삭제
- 관리자 계정은 환경변수 `ADMIN_PASSWORD`로만 만들어집니다. 코드와 문서에는 비밀번호가 없습니다.

<details>
<summary>📸 화면 더 보기 (인식 결과 시각화, 관리자 화면)</summary>

| 인식 결과 시각화 | 관리자 화면 |
|:---:|:---:|
| <img src="docs/images/screen_visualization.png" width="380"> | <img src="docs/images/screen_admin.png" width="460"> |

인식된 줄마다 종류를 색으로 표시합니다. 🟩 품목 · 🟥 총액 · 🟦 결제 · 🟧 부가세/거스름돈 · ⬜ 기타

</details>

## 동작 구조

<img src="docs/images/process_flow.png" width="860">

| 단계 | 하는 일 |
|---|---|
| **검증·저장** | 실제 이미지인지 디코딩해서 확인하고, `업로드시각_랜덤ID`로 저장합니다. 원래 파일명은 `meta.json`에 보관합니다. |
| **전처리** | 크기 정규화 → 노이즈 제거(NLM) → 조명 보정 → 기울기 보정(투영 프로파일) → 대비 정리 → 작은 글자 확대 |
| **OCR** | 1MB 업로드 한도에 맞게 자동 압축하고, 단어별 좌표까지 받아 옵니다. 실패하면 사유를 기록합니다. |
| **파싱** | 단어 좌표로 줄을 다시 묶습니다. 키워드 우선순위로 총액을 고르고, 단가·수량·금액 칸을 구분한 뒤 교차 검증합니다. |

`services/receipt_pipeline.py` 하나로 묶여 있어서, 웹 요청과 평가 스크립트가 같은 코드를 실행합니다.

## 기술 스택

| 구분 | 사용 기술 |
|---|---|
| Backend | Python, Flask, Flask-SQLAlchemy (SQLite), Gunicorn |
| 이미지 처리 | OpenCV, NumPy |
| OCR | OCR.space API (Engine 2, 한국어) |
| Frontend | Jinja2 템플릿, Vanilla JS (Canvas 시각화) |
| 테스트 | pytest, 합성 영수증 생성기(Pillow), 평가·벤치마크 스크립트 |
| 배포 | Docker, Docker Compose, GitHub Actions / Jenkins |

## 성능 개선 과정

v1.0을 직접 테스트해 보니 휴대폰 사진에서는 품목을 거의 인식하지 못했습니다. 그래서 정답이 있는 테스트 영수증을 먼저 만들고, 수치를 보면서 개선했습니다.

### 1. 전처리: 노이즈가 커지고 기울기 보정이 작동하지 않던 문제

<img src="docs/images/preprocess_before_after.jpg" width="820">

| | 개선 전 | 개선 후 |
|---|---|---|
| 노이즈 | 이진화 후 샤프닝 → 종이 결이 검은 점으로 굳음 | 노이즈 세기를 추정해 이진화 **전에** 제거 |
| 기울기 | 노이즈 점까지 글자로 계산 → 항상 0° | 노이즈를 지운 글자로 투영 프로파일 탐색 (20장 평균 오차 0.04°, 최대 0.3°) |
| 출력 | 흑백 이진화 | 회색조 (실험 결과 이진화하면 '합계'를 '한계'로 오인식) |

### 2. 정확도 (20장)

| 지표 | 개선 전 | 개선 후 |
|---|:---:|:---:|
| 총액 | 35% | **100%** |
| 품목 | 2% | **95%** |
| 결제수단 | 25% | **100%** |
| 날짜 | 기능 없음 | **100%** |
| 처리 성공 | 80% | **100%** |

### 3. 레이턴시 (업로드 → 결과 화면, 20장, ms)

| 구간 | 평균 | 중앙값 | p95 | 최대 |
|---|---:|---:|---:|---:|
| **전체 (체감)** | **2,473** | 2,452 | 3,074 | 3,112 |
| └ 전처리 | 194 | 151 | 481 | 497 |
| └ OCR API | 2,256 | 2,132 | 2,912 | 2,945 |
| └ 파싱 + 저장 + 화면 | 23 | 13 | 63 | 93 |

전체 시간의 **91%는 외부 OCR API 대기 시간**이고, 자체 처리는 평균 0.2초입니다.

> 측정 조건: 로컬 Flask 개발 서버에서 순차 업로드, 1회 측정 / 측정 원본 데이터는 `bench_results/`  
> OCR.space 결과는 같은 이미지라도 실행마다 조금씩 달라질 수 있습니다.

## 트러블슈팅

<details>
<summary><b>① '받은금액 50,000원'이 총액으로 잡힘</b></summary>

- **문제**: 현금 영수증의 총액이 29,000원인데 50,000원으로 인식됐습니다.
- **원인**: 키워드가 있는 줄의 금액 중 **가장 큰 값**을 총액으로 골랐기 때문입니다.
- **해결**: 키워드에 우선순위를 두었습니다(결제금액 > 합계 > 결제수단 합). 받은금액·거스름돈·부가세 줄은 총액 후보에서 제외하고, `받은금액 − 거스름돈 = 총액`으로 검증합니다.

</details>

<details>
<summary><b>② '계란 7,900원'이 합계 후보가 됨</b></summary>

- **원인**: 합계 키워드 목록에 `계`가 있어서, `계란`을 포함한 줄도 매칭됐습니다.
- **해결**: 키워드를 **줄 맨 앞의 라벨**과만 비교하도록 바꿨습니다. `계` 한 글자는 라벨 전체가 `계`일 때만 인정합니다.

</details>

<details>
<summary><b>③ 기울어진 사진에서 품목명과 금액이 다른 줄로 분리됨</b></summary>

- **원인**: OCR 텍스트의 줄 순서를 그대로 썼습니다. 4°만 기울어도 오른쪽 금액이 다음 줄로 밀립니다.
- **해결**: OCR의 **단어별 좌표**를 받아 같은 높이의 단어끼리 다시 묶었습니다. 이웃 단어의 높이 차이로 남은 기울기도 추정해서 보정합니다.
- **결과**: 기울어진 사진에서도 품목명과 금액이 같은 줄로 묶입니다. 품목 인식률 2% → 95%는 이 줄 묶기와 전처리·파싱 개선을 모두 합친 결과입니다.

</details>

<details>
<summary><b>④ 휴대폰 원본 사진(4MB)이 '인식 완료'인데 결과가 비어 있음</b></summary>

- **원인**: OCR.space 무료 플랜의 1MB 한도 때문에 `413` 오류가 났습니다. 그런데 코드가 이 오류를 빈 문자열로 삼켜서 성공처럼 보였습니다.
- **해결**: 전송할 때만 PNG → JPEG → 축소 순으로 1MB 아래로 맞추고, 받은 좌표는 원래 크기로 되돌립니다. 실패하면 사유를 저장하고 화면에 표시합니다.

</details>

<details>
<summary><b>⑤ 한글 파일명 업로드 시 500 오류</b></summary>

- **원인**: `secure_filename('영수증.jpg')`의 결과가 `'jpg'`입니다. 확장자가 사라져 처리 중에 오류가 났고, 같은 이름의 파일은 서로 덮어썼습니다.
- **해결**: 저장 파일명은 `업로드시각_랜덤ID`로 만들고, 원래 파일명은 메타데이터로 분리했습니다.

</details>

<details>
<summary><b>⑥ 로그인 없이 다른 사람의 영수증 이미지에 접근 가능</b></summary>

- **원인**: 이미지 제공 라우트와 상세 라우트에 권한 검사가 없었습니다.
- **해결**: 모든 사용자 라우트에 본인 또는 관리자만 허용하는 데코레이터를 적용했습니다. 경로 이동(`..`, 숨김파일)도 차단하고, 라우트 이름과 겹치는 아이디(`health`, `login` 등)는 가입을 막았습니다.
- **추가 조치**: 코드에 있던 기본 관리자 비밀번호와 세션 서명 키(`SECRET_KEY`) 기본값을 없앴습니다. 고정 키가 있으면 세션 쿠키를 위조해 관리자로 로그인할 수 있습니다.

</details>

## 시작하기

**준비물**: Python 3.10 이상, [OCR.space 무료 API 키](https://ocr.space/ocrapi/freekey)

```bash
git clone https://github.com/wldn7601/OCR_project.git && cd OCR_project
python -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env        # OCR_SPACE_API_KEY, SECRET_KEY 입력
python main.py              # → http://localhost:5000
```

회원가입 후 로그인하고 영수증 사진을 올리면 됩니다.

<details>
<summary>Docker로 실행</summary>

```bash
docker build -t receipt-ocr .
docker run -d --name ocr_web --env-file .env -p 8000:8000 \
  -v "$PWD/images:/app/images" -v "$PWD/results:/app/results" -v "$PWD/instance:/app/instance" \
  receipt-ocr                                               # → http://localhost:8000
```

`-v` 볼륨으로 업로드 이미지, 결과, DB를 컨테이너 밖에 저장하기 때문에 컨테이너를 지워도 데이터가 남습니다. 운영 서버에서는 같은 설정이 들어 있는 `docker-compose.yml`로 Docker Hub 이미지를 받아 실행합니다(`docker compose up -d`).

</details>

### 환경변수 (`.env`)

| 이름 | 필수 | 설명 |
|---|:---:|---|
| `OCR_SPACE_API_KEY` | ✅ | OCR.space API 키 |
| `SECRET_KEY` | ✅ | 세션 서명 키. `python -c "import secrets; print(secrets.token_hex(32))"`로 생성 |
| `ADMIN_PASSWORD` | | 관리자 계정 비밀번호(8자 이상). 비워 두면 관리자 계정을 만들지 않고, 값을 바꾼 뒤 재시작하면 비밀번호가 바뀝니다. |
| `DATABASE_URL` | | 기본값 `sqlite:///ocr_project.db` |

## 테스트와 평가

```bash
pip install -r requirements-dev.txt

python -m pytest -q tests                                       # 단위 테스트 64개 (API 호출 없음)
python tools/make_test_receipts.py --font-dir <한글폰트 폴더>      # 합성 영수증 20장 + 정답 JSON 생성
python tools/evaluate.py                                        # 실제 OCR로 정확도 측정
python tools/benchmark.py --user <아이디> --password <비밀번호>     # 실행 중인 서버로 레이턴시 + 정확도 측정
```

| 테스트 범위 | 내용 |
|---|---|
| 파싱 | 위 트러블슈팅 사례 재현, 숫자 오탈자, 줄 재구성, 실제 OCR 응답 픽스처 |
| 전처리 | 기울기 −8°~6° 복원, 강한 노이즈에서 기울기 추정 |
| 저장·권한 | 한글 파일명, 덮어쓰기, 가짜 이미지, 다른 사용자 접근, 경로 이동, 회원가입 검증 |
| 관리자 계정 | 환경변수 기반 생성·변경, 고정 `SECRET_KEY` 미사용 |

합성 영수증은 시드가 고정되어 있어 언제 실행해도 같은 이미지가 만들어집니다. 함정 사례도 일부러 넣었습니다(계란, 받은금액, 부가세, 카드번호, 영어 품목, 원본 크기 사진).

## 프로젝트 구조

```
OCR_project/
├── main.py                     # Flask 앱, 설정, 관리자 계정 초기화
├── models/models.py            # User 테이블
├── routes/
│   ├── auth_routes.py          # 회원가입·로그인·로그아웃
│   ├── user_routes.py          # 업로드, 목록, 상세, 삭제 (본인/관리자만 접근)
│   ├── admin_routes.py         # 사용자 관리
│   └── health_routes.py        # 헬스체크
├── services/
│   ├── receipt_pipeline.py     # 전처리 → OCR → 파싱
│   ├── preprocess_service.py   # 이미지 전처리
│   ├── ocrspace_service.py     # OCR.space 호출
│   ├── parse_receipt_service.py  # 줄 재구성, 금액 파싱, 교차 검증
│   └── storage_service.py      # 업로드 검증, 저장, 조회, 삭제
├── templates/  static/         # 화면
├── tests/                      # pytest + 픽스처(영수증 20장, OCR 응답)
├── tools/                      # 영수증 생성기, 평가, 벤치마크
├── bench_results/              # 개선 전후 측정 결과
└── docs/images/                # README 이미지
```

<details>
<summary>업로드 데이터 저장 위치</summary>

```
images/<user>/original/<id>.jpg        업로드 원본
images/<user>/preprocessed/<id>.png    전처리 결과
results/<user>/<id>/meta.json          원래 파일명, 업로드 시각, 처리 상태·실패 사유
results/<user>/<id>/all.json           전처리 내역 + OCR 원본(텍스트, 단어 좌표)
results/<user>/<id>/result.json        파싱 결과
```

</details>

## 배포

<img src="docs/images/architecture.png" width="860">

| 구분 | 내용 |
|---|---|
| 서버 | Kakao Cloud 가상 서버, Docker Compose로 `ocr_web` 컨테이너 실행 |
| 도메인·HTTPS | Cloudflare DNS로 `wldn7601.store`를 서버 IP에 연결하고 HTTPS 적용 |
| CI/CD | GitHub Actions로 먼저 구축한 뒤 Jenkins로도 같은 파이프라인 구성. 둘 중 하나만 활성화해서 사용 |
| 이미지 태그 | 빌드마다 `githubAction-YYYYMMDD-커밋7자리` 또는 `jenkins-YYYYMMDD-커밋7자리`와 `latest`를 함께 푸시해서 배포 버전을 구분 |
| 데이터 유지 | 업로드 이미지(`images/`), 결과(`results/`), DB(`instance/`)를 볼륨으로 분리해서 재배포해도 유지 |
| 상태 확인 | `GET /health`를 Docker 헬스체크로 20초마다 확인 |

**배포 흐름 (GitHub Actions)**
1. `main` 브랜치에 push
2. Docker 이미지 빌드 → 버전 태그와 `latest`로 Docker Hub에 푸시
3. SSH로 서버에 접속해서 `docker compose pull` → `docker compose up -d` → 이전 이미지 정리

> 현재는 서버 운영을 종료한 상태입니다.

## 한계와 다음 단계

- **평가 데이터가 합성 영수증입니다.** 실제 영수증 사진(구겨짐, 원근 왜곡, 다양한 양식)으로 평가 세트를 넓힐 계획입니다.
- **OCR 엔진의 한계가 남아 있습니다.** 혼자 떨어진 한 자리 수량 숫자를 놓치거나 비슷한 글자를 혼동합니다(된장→된창). 수량을 읽지 못하면 "추정"으로 표시합니다.
- **처리 방식이 동기식입니다.** 업로드 요청이 OCR이 끝날 때까지 기다립니다. 비동기 작업 큐로 바꾸면 체감 대기 시간을 줄일 수 있습니다.
