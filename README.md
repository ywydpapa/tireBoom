# 타이어성지

FastAPI와 SQLite로 만든 타이어 가격 비교·방문 예약 데모입니다. 타이어비즈의 공개된 서비스 흐름(차량 선택, 주변 가격 비교, 예약과 타이어 관리 도구)을 참고하되, 타이어성지의 별도 화면과 샘플 데이터로 구성했습니다.

## 실행

Windows PowerShell에서 프로젝트 폴더를 열고 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn main:app --reload
```

브라우저에서 `http://127.0.0.1:8000`을 열어 이용하고, API 문서는 `http://127.0.0.1:8000/docs`에서 확인합니다. 데이터베이스 파일은 프로젝트 루트의 `tireboom.db`에 생성됩니다. 다른 경로를 쓰려면 실행 전에 `TIREBOOM_DATABASE` 환경 변수를 지정하세요.

Docker 등에서 프로젝트 루트를 `/app`에 배치하면 진입 파일은 `/app/main.py`이며, 다음처럼 실행합니다.

```sh
uvicorn main:app --app-dir /app --host 0.0.0.0 --port 8000
```

## 주요 기능

- 이메일·비밀번호 회원가입과 로그인, 보안 쿠키 세션
- 첫 실행 시 생성되는 관리자 계정과 관리자 전용 차량·타이어 상품 등록
- 관리자가 등록한 차량 브랜드·모델·복수 타이어 규격을 검색 카탈로그에서 제공
- 차량 브랜드·모델별 권장 타이어 사이즈 검색
- 지역, 앞·뒤 교체 수량별 타이어·매장 가격 비교
- 방문 날짜·연락처를 입력하는 예약과 매장 확인 QR 발급
- 텍스트/링크 QR 발급, QR 이미지 업로드 판독
- 지원 브라우저의 카메라 QR 스캔(HTTPS 또는 localhost 필요)
- 타이어 자가 점검 체크리스트와 교체 주기 참고 계산
- 프로젝트 루트 `main.py` 진입점, FastAPI JSON API와 SQLite 영속 저장

## API

- `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- `POST /api/vehicles`, `POST /api/tire-products` (관리자만 등록 가능)
- `GET /api/brands`, `GET /api/models?brand=기아자동차`
- `GET /api/tires?brand=기아자동차&model=K5&tire_size=215%2F55R17&region=부산&front_count=2&rear_count=2`
- `POST /api/reservations`, `GET /api/reservations/{id}/qr`
- `GET /api/qr?text=공유할내용`, `POST /api/qr/read` (multipart `file`)

## 테스트

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

## 데모 데이터 안내

현재 차량·매장·가격은 동작 확인용 샘플입니다. 첫 실행 때 `admin@tireboom.local` 관리자 계정이 만들어지고, 임의 생성된 비밀번호는 데이터베이스 파일과 같은 폴더의 `.admin-credentials`에 기록됩니다. 이 파일은 Git에 포함되지 않으므로 안전하게 보관하세요. 직접 관리자 계정을 지정하려면 첫 실행 전에 `TIREBOOM_ADMIN_EMAIL`과 12자 이상의 `TIREBOOM_ADMIN_PASSWORD`를 함께 설정합니다. 이미 관리자가 생성된 DB에는 자동으로 새 비밀번호를 덮어쓰지 않습니다. 차량과 타이어 상품 등록 API 및 화면은 관리자 권한이 있어야 사용할 수 있습니다. 비밀번호는 PBKDF2-HMAC-SHA256으로 해시하고 로그인은 서명된 쿠키 세션을 사용합니다. 기본 세션 서명 키는 `.tireboom-secret`에 생성되며 Git에는 포함되지 않습니다. 운영 배포에서는 `TIREBOOM_SECRET_KEY`에 강한 비밀 값을 설정하고 HTTPS 환경에서 `TIREBOOM_HTTPS_ONLY=true`를 사용하세요. 운영 전에 계정 가입 제한, 로그인 시도 제한, 이메일 확인, 개인정보 보관·파기 정책, 실제 매장 재고·가격 연동을 추가해야 합니다. 예약자 이름과 전화번호가 로컬 SQLite에 저장되므로 운영 환경에 그대로 배포하지 마세요. 교체 주기 계산은 실제 마모도를 측정하지 않는 참고용 추정치입니다.
