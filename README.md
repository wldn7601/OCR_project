# OCR_project

---

## url 링크
[내 OCR 서비스 접속하기](https://wldn7601.store/)
(https://wldn7601.store/)

---

## 환경
* 파이썬 3.12 버전으로 가상환경 생성
* OCR_Space api 이용
* flask
* template으로 페이지 생성

---

## 폴더 및 파일 설명

### models
SQLAlchemy를 이용해서 user 테이블 정의

users 테이블 요소
* 유저 id
* email
* 해시된 비밀번호
* 생성 일시


### routes
flask의 라우팅을 종류별로 정리

* admin_route
admin 사용자로 로그인 라우팅

* auth_route
사용자별로 회원가입, 로그인, 로그아웃 라우팅

* user_route
사용자로 로그인했을 때의 라우팅
이미지 디테일 라우팅
이미지 삭제 라우팅


### services
다른 파일에서 쓰는 서비스 정의

* storage_service
업로드 검증 (확장자 + 실제 이미지 디코딩, 최대 15MB)
영수증마다 고유 ID(`업로드시각_랜덤`)로 저장 → 한글 파일명·같은 이름 덮어쓰기 문제 없음
원래 파일명, 처리 상태, 실패 사유는 `meta.json`에 기록

* preprocess_service
크기 정규화 → 노이즈 제거(NLM) → 조명 보정 → 기울기 보정(투영 프로파일) → 대비 정리 → 작은 글자 확대

* ocrspace_service
OCR.space api 이용 (api 키는 .env에 저장)
무료 플랜 1MB 한도에 맞춰 자동 압축, 단어별 좌표 수집, 오류 메시지 반환

* parse_receipt_service
단어 좌표로 줄 재구성 → 품목 / 총액 / 결제수단 / 부가세 / 거스름돈 / 날짜 추출
품목 합계·결제 금액·거스름돈으로 교차 검증

* receipt_pipeline
전처리 → OCR → 파싱을 한 번에 실행 (웹과 평가 스크립트가 같은 코드를 사용)

### static
template에서 적용할 css, js 정의

### templates
flask에서 렌더링할 html 저으이

### main.py
실제 실행 함수

---

## 사용 방법

### 1. 페이지 접속
퍼블릭ip:5000으로 접속

### 2. 로그인 및 회원가입
관리자 로그인
* admin, admin으로 잡속
* 회원가입한 유저 확인
* 유저별로 어떤 이미지 업로드하고 영수증 금액이 얼마인지 확인

사용자 회원가입
* id, password, email 입력
* id는 중복 안됨

사용자 로그인
* 알맞은 id, password 입력
* 로그인된 유저가 아닌 사람이 url로 접속 불가

### 3. 사용자로 로그인했을 시
이미지 업로드
* png, jpg, jpeg 확장자만 업로드 가능
* 업로드 후 OCR 적용

업로드한 이미지 삭제
* 삭제 버튼을 누르면 해당 이미지 삭제
* 그럼 헤당 이미지, 전처리 이미지, 결과가 폴더에서 삭제됨

업로드 이미지 디테일
* OCR 적용한 이미지면 페이지에 표시됨
* 미리보기 사진을 누르면 해당 이미지의 디테일 정보 확인


---

### 4. 관리자로 로그인했을 시
사용자 목록 보기
* 사용자 삭제를 누르면 해당 사용자 삭제
* 업로드한 이미지, 전처리 이미지, 결과에서 유저 폴더 삭제

사용자의 정보 보기
* 해당 사용자가 어떤 이미지를 올렸는지 확인
* 해당 사용자가 영수증에서 얼마나 지불했는지 확인

---

## 테스트 / 평가

```bash
pip install -r requirements-dev.txt

# 단위 테스트 (OCR API 호출 없음)
python -m pytest -q tests

# 평가용 합성 영수증 생성 (정답 JSON 포함)
python tools/make_test_receipts.py --font-dir /mnt/c/Windows/Fonts

# 실제 OCR로 정확도 측정 (영수증 1장당 API 1회)
python tools/evaluate.py
```
