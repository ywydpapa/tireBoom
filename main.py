from __future__ import annotations

import io
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import base64
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Iterator
from uuid import uuid4

import qrcode
import zxingcpp
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator
from PIL import Image, UnidentifiedImageError
from starlette.requests import Request
from starlette.middleware.sessions import SessionMiddleware

PROJECT_ROOT = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.environ.get("TIREBOOM_DATABASE", PROJECT_ROOT / "tireboom.db"))
PHONE_PATTERN = re.compile(r"^01[016789]-?\d{3,4}-?\d{4}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
TIRE_SIZE_PATTERN = re.compile(r"^\d{3}/\d{2}R\d{2}$")
PASSWORD_ITERATIONS = 600_000
MAX_QR_IMAGE_BYTES = 5 * 1024 * 1024
MAX_QR_IMAGE_PIXELS = 20_000_000

VEHICLES = (
    ("현대자동차", "아반떼", "205/55R16"),
    ("현대자동차", "쏘나타", "215/55R17"),
    ("현대자동차", "그랜저", "225/55R17"),
    ("현대자동차", "싼타페", "235/60R18"),
    ("기아자동차", "K5", "215/55R17"),
    ("기아자동차", "쏘렌토", "235/60R18"),
    ("기아자동차", "스포티지", "235/55R19"),
    ("기아자동차", "레이", "165/60R14"),
    ("제네시스", "G80", "245/45R19"),
    ("제네시스", "GV70", "235/55R19"),
    ("한국GM", "트랙스", "215/55R18"),
    ("르노코리아", "QM6", "225/60R18"),
    ("BMW", "3시리즈", "225/50R17"),
    ("벤츠", "C클래스", "225/50R17"),
    ("테슬라", "모델 3", "235/45R18"),
)
REGIONS = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기남부", "경기북부", "강원", "충청", "전라", "경상", "제주")
SHOPS = (
    ("사계절타이어 강남점", "서울", "서울 강남구 테헤란로 12", 4.9, 18),
    ("붐타이어 해운대점", "부산", "부산 해운대구 센텀로 24", 4.8, 24),
    ("안심타이어 수성점", "대구", "대구 수성구 달구벌대로 81", 4.7, 31),
    ("드라이브타이어 수원점", "경기남부", "경기 수원시 권선구 15", 4.8, 27),
    ("우리동네 타이어", "인천", "인천 남동구 인주대로 40", 4.6, 12),
)
TIRE_CATALOG = (
    ("한국타이어", "키너지 ST AS", 125000),
    ("금호타이어", "솔루스 TA21", 112000),
    ("넥센타이어", "엔페라 AU7", 138000),
    ("미쉐린", "프라이머시 투어 A/S", 198000),
)


def load_session_secret() -> str:
    configured_secret = os.environ.get("TIREBOOM_SECRET_KEY")
    if configured_secret:
        return configured_secret
    secret_path = PROJECT_ROOT / ".tireboom-secret"
    try:
        return secret_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        secret = secrets.token_urlsafe(48)
        try:
            with secret_path.open("x", encoding="utf-8") as secret_file:
                secret_file.write(secret)
        except FileExistsError:
            return secret_path.read_text(encoding="utf-8").strip()
        return secret


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(derived_key).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    algorithm, iterations, encoded_salt, encoded_key = stored_hash.split("$", maxsplit=3)
    if algorithm != "pbkdf2_sha256":
        return False
    salt = base64.urlsafe_b64decode(encoded_salt)
    expected_key = base64.urlsafe_b64decode(encoded_key)
    actual_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    return hmac.compare_digest(actual_key, expected_key)


@contextmanager
def connect_db() -> Iterator[sqlite3.Connection]:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    with connect_db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                tire_size TEXT NOT NULL,
                rear_tire_size TEXT NOT NULL DEFAULT '',
                created_by INTEGER REFERENCES users(id),
                UNIQUE(brand, model, tire_size, rear_tire_size)
            );
            CREATE TABLE IF NOT EXISTS shops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                region TEXT NOT NULL,
                address TEXT NOT NULL,
                rating REAL NOT NULL,
                review_count INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reservations (
                id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                shop_id INTEGER NOT NULL REFERENCES shops(id),
                brand TEXT NOT NULL,
                model TEXT NOT NULL,
                tire_name TEXT NOT NULL,
                tire_size TEXT NOT NULL,
                rear_tire_size TEXT NOT NULL DEFAULT '',
                front_count INTEGER NOT NULL,
                rear_count INTEGER NOT NULL,
                appointment_date TEXT NOT NULL,
                total_price INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tire_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                name TEXT NOT NULL,
                unit_price INTEGER NOT NULL,
                created_by INTEGER REFERENCES users(id),
                UNIQUE(brand, name)
            );
            """
        )
        user_columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
        if "role" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        unique_vehicle_keys = []
        for index in connection.execute("PRAGMA index_list(vehicles)").fetchall():
            if index["unique"]:
                columns = connection.execute(f"PRAGMA index_info('{index['name']}')").fetchall()
                unique_vehicle_keys.append(tuple(column["name"] for column in columns))
        if ("brand", "model") in unique_vehicle_keys or ("brand", "model", "tire_size") in unique_vehicle_keys:
            vehicle_columns = {row["name"] for row in connection.execute("PRAGMA table_info(vehicles)")}
            rear_select = "CASE WHEN rear_tire_size IS NULL OR rear_tire_size = '' THEN tire_size ELSE rear_tire_size END" if "rear_tire_size" in vehicle_columns else "tire_size"
            connection.executescript(
                f"""
                ALTER TABLE vehicles RENAME TO vehicles_legacy;
                CREATE TABLE vehicles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    brand TEXT NOT NULL,
                    model TEXT NOT NULL,
                    tire_size TEXT NOT NULL,
                    rear_tire_size TEXT NOT NULL DEFAULT '',
                    created_by INTEGER REFERENCES users(id),
                    UNIQUE(brand, model, tire_size, rear_tire_size)
                );
                INSERT OR IGNORE INTO vehicles (brand, model, tire_size, rear_tire_size)
                    SELECT brand, model, tire_size, {rear_select} FROM vehicles_legacy;
                DROP TABLE vehicles_legacy;
                """
            )
        vehicle_columns = {row["name"] for row in connection.execute("PRAGMA table_info(vehicles)")}
        if "created_by" not in vehicle_columns:
            connection.execute("ALTER TABLE vehicles ADD COLUMN created_by INTEGER REFERENCES users(id)")
        if "rear_tire_size" not in vehicle_columns:
            connection.execute("ALTER TABLE vehicles ADD COLUMN rear_tire_size TEXT NOT NULL DEFAULT ''")
        connection.execute(
            "UPDATE vehicles SET rear_tire_size = tire_size WHERE rear_tire_size IS NULL OR rear_tire_size = ''"
        )
        reservation_columns = {row["name"] for row in connection.execute("PRAGMA table_info(reservations)")}
        if "rear_tire_size" not in reservation_columns:
            connection.execute("ALTER TABLE reservations ADD COLUMN rear_tire_size TEXT NOT NULL DEFAULT ''")
        connection.execute(
            "UPDATE reservations SET rear_tire_size = tire_size WHERE rear_tire_size IS NULL OR rear_tire_size = ''"
        )
        if connection.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0] == 0:
            connection.executemany(
                "INSERT INTO vehicles (brand, model, tire_size, rear_tire_size) VALUES (?, ?, ?, ?)",
                [(brand, model, size, size) for brand, model, size in VEHICLES],
            )
        if connection.execute("SELECT COUNT(*) FROM tire_products").fetchone()[0] == 0:
            connection.executemany(
                "INSERT INTO tire_products (brand, name, unit_price) VALUES (?, ?, ?)",
                TIRE_CATALOG,
            )
        if connection.execute("SELECT COUNT(*) FROM shops").fetchone()[0] == 0:
            connection.executemany(
                "INSERT INTO shops (name, region, address, rating, review_count) VALUES (?, ?, ?, ?, ?)",
                SHOPS,
            )


def ensure_bootstrap_admin() -> None:
    configured_email = os.environ.get("TIREBOOM_ADMIN_EMAIL")
    configured_password = os.environ.get("TIREBOOM_ADMIN_PASSWORD")
    if bool(configured_email) != bool(configured_password):
        raise RuntimeError("TIREBOOM_ADMIN_EMAIL과 TIREBOOM_ADMIN_PASSWORD를 함께 설정해야 합니다.")
    if configured_email and not EMAIL_PATTERN.fullmatch(configured_email.strip().lower()):
        raise RuntimeError("TIREBOOM_ADMIN_EMAIL에 올바른 이메일 주소를 설정해 주세요.")
    if configured_password and len(configured_password) < 12:
        raise RuntimeError("TIREBOOM_ADMIN_PASSWORD는 12자 이상이어야 합니다.")

    admin_email = (configured_email or "admin@tireboom.local").strip().lower()
    display_name = os.environ.get("TIREBOOM_ADMIN_NAME", "타이어붐 관리자").strip() or "타이어붐 관리자"
    password = configured_password or secrets.token_urlsafe(18)
    generated_credentials = configured_password is None

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone():
            return

        existing_user = connection.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
        if existing_user and generated_credentials:
            while True:
                admin_email = f"admin-{secrets.token_hex(4)}@tireboom.local"
                if not connection.execute("SELECT 1 FROM users WHERE email = ?", (admin_email,)).fetchone():
                    break

        if existing_user and not generated_credentials:
            connection.execute(
                "UPDATE users SET role = 'admin', password_hash = ?, display_name = ? WHERE id = ?",
                (hash_password(password), display_name, existing_user["id"]),
            )
        else:
            connection.execute(
                "INSERT INTO users (email, display_name, password_hash, role) VALUES (?, ?, ?, 'admin')",
                (admin_email, display_name, hash_password(password)),
            )

    if generated_credentials:
        credential_file = DATABASE_PATH.with_name(".admin-credentials")
        credential_file.write_text(
            json.dumps({"email": admin_email, "password": password}, indent=2) + "\n",
            encoding="utf-8",
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    ensure_bootstrap_admin()
    yield


app = FastAPI(title="타이어붐", description="차량별 타이어 가격 비교와 장착 예약", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=load_session_secret(),
    session_cookie="tireboom_session",
    max_age=60 * 60 * 24 * 14,
    same_site="lax",
    https_only=os.environ.get("TIREBOOM_HTTPS_ONLY", "").lower() == "true",
)
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=PROJECT_ROOT / "app" / "templates")


class AccountRegistration(BaseModel):
    display_name: str = Field(min_length=2, max_length=40)
    email: str = Field(min_length=6, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("이름을 두 글자 이상 입력해 주세요.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("올바른 이메일 주소를 입력해 주세요.")
        return normalized


class LoginRequest(BaseModel):
    email: str = Field(min_length=6, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("올바른 이메일 주소를 입력해 주세요.")
        return normalized


def normalize_tire_size_text(value: str) -> str:
    normalized = value.strip().upper().replace(" ", "")
    if not TIRE_SIZE_PATTERN.fullmatch(normalized):
        raise ValueError("타이어 규격은 205/55R16 형식으로 입력해 주세요.")
    return normalized


class VehicleRegistration(BaseModel):
    brand: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=60)
    tire_size: str = Field(min_length=7, max_length=12)
    rear_tire_size: str | None = Field(default=None, max_length=12)

    @field_validator("brand", "model")
    @classmethod
    def normalize_vehicle_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("차량 브랜드와 모델을 입력해 주세요.")
        return normalized

    @field_validator("tire_size")
    @classmethod
    def normalize_tire_size(cls, value: str) -> str:
        return normalize_tire_size_text(value)

    @field_validator("rear_tire_size")
    @classmethod
    def normalize_rear_tire_size(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_tire_size_text(value)


class TireProductRegistration(BaseModel):
    brand: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=80)
    unit_price: int = Field(gt=0, le=2_000_000)

    @field_validator("brand", "name")
    @classmethod
    def normalize_tire_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("타이어 브랜드와 상품명을 입력해 주세요.")
        return normalized


class ReservationRequest(BaseModel):
    customer_name: str = Field(min_length=2, max_length=30)
    phone: str = Field(min_length=10, max_length=13)
    shop_id: int = Field(gt=0)
    brand: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=40)
    tire_name: str = Field(min_length=1, max_length=80)
    tire_size: str = Field(min_length=1, max_length=20)
    rear_tire_size: str | None = Field(default=None, max_length=20)
    front_count: int = Field(ge=0, le=2)
    rear_count: int = Field(ge=0, le=2)
    appointment_date: date

    @field_validator("customer_name")
    @classmethod
    def normalize_customer_name(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("이름을 두 글자 이상 입력해 주세요.")
        return normalized


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {"regions": REGIONS})


def public_user(user: sqlite3.Row) -> dict[str, str | int | bool]:
    return {
        "id": user["id"],
        "email": user["email"],
        "display_name": user["display_name"],
        "is_admin": user["role"] == "admin",
    }


def require_current_user(request: Request) -> sqlite3.Row:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    with connect_db() as connection:
        user = connection.execute(
            "SELECT id, email, display_name, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    return user


def require_admin_user(request: Request) -> sqlite3.Row:
    user = require_current_user(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="관리자 권한이 필요합니다.")
    return user


@app.post("/api/auth/register", status_code=201)
def register_account(account: AccountRegistration, request: Request):
    with connect_db() as connection:
        try:
            cursor = connection.execute(
                "INSERT INTO users (email, display_name, password_hash) VALUES (?, ?, ?)",
                (account.email, account.display_name, hash_password(account.password)),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="이미 가입된 이메일입니다.") from exc
        user_id = cursor.lastrowid
    request.session.clear()
    request.session["user_id"] = user_id
    return {
        "user": {
            "id": user_id,
            "email": account.email,
            "display_name": account.display_name,
            "is_admin": False,
        }
    }


@app.post("/api/auth/login")
def login_account(credentials: LoginRequest, request: Request):
    with connect_db() as connection:
        user = connection.execute(
            "SELECT id, email, display_name, password_hash, role FROM users WHERE email = ?",
            (credentials.email,),
        ).fetchone()
    if user is None or not verify_password(credentials.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호를 확인해 주세요.")
    request.session.clear()
    request.session["user_id"] = user["id"]
    return {"user": public_user(user)}


@app.get("/api/auth/me")
def current_account(request: Request):
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        return {"user": None}
    with connect_db() as connection:
        user = connection.execute(
            "SELECT id, email, display_name, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if user is None:
        request.session.clear()
        return {"user": None}
    return {"user": public_user(user)}


@app.post("/api/auth/logout")
def logout_account(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/brands")
def list_brands():
    with connect_db() as connection:
        return [row["brand"] for row in connection.execute("SELECT DISTINCT brand FROM vehicles ORDER BY brand")]


@app.get("/api/models")
def list_models(brand: Annotated[str, Query(min_length=1, max_length=40)]):
    with connect_db() as connection:
        rows = connection.execute(
            "SELECT model, tire_size, rear_tire_size FROM vehicles WHERE brand = ? ORDER BY model, tire_size, rear_tire_size",
            (brand,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/vehicles", status_code=201)
def register_vehicle(vehicle: VehicleRegistration, request: Request):
    user = require_admin_user(request)
    rear_size = vehicle.rear_tire_size or vehicle.tire_size
    with connect_db() as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO vehicles (brand, model, tire_size, rear_tire_size, created_by)
                VALUES (?, ?, ?, ?, ?)
                """,
                (vehicle.brand, vehicle.model, vehicle.tire_size, rear_size, user["id"]),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="이 차량과 타이어 규격은 이미 등록되어 있습니다.") from exc
    return {
        "id": cursor.lastrowid,
        "brand": vehicle.brand,
        "model": vehicle.model,
        "tire_size": vehicle.tire_size,
        "rear_tire_size": rear_size,
    }


@app.post("/api/tire-products", status_code=201)
def register_tire_product(product: TireProductRegistration, request: Request):
    user = require_admin_user(request)
    with connect_db() as connection:
        try:
            cursor = connection.execute(
                """
                INSERT INTO tire_products (brand, name, unit_price, created_by)
                VALUES (?, ?, ?, ?)
                """,
                (product.brand, product.name, product.unit_price, user["id"]),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="같은 브랜드의 타이어 상품이 이미 등록되어 있습니다.") from exc
    return {"id": cursor.lastrowid, **product.model_dump()}


@app.get("/api/tires")
def search_tires(
    brand: Annotated[str, Query(min_length=1, max_length=40)],
    model: Annotated[str, Query(min_length=1, max_length=40)],
    region: Annotated[str, Query(min_length=1, max_length=20)],
    front_count: Annotated[int, Query(ge=0, le=2)] = 2,
    rear_count: Annotated[int, Query(ge=0, le=2)] = 2,
    tire_size: Annotated[str | None, Query(min_length=7, max_length=12)] = None,
    rear_tire_size: Annotated[str | None, Query(min_length=7, max_length=12)] = None,
):
    if front_count + rear_count == 0:
        raise HTTPException(status_code=422, detail="교체할 타이어 수량을 선택해 주세요.")
    with connect_db() as connection:
        if tire_size is None:
            vehicle = connection.execute(
                "SELECT tire_size, rear_tire_size FROM vehicles WHERE brand = ? AND model = ? ORDER BY tire_size, rear_tire_size LIMIT 1",
                (brand, model),
            ).fetchone()
        elif rear_tire_size is None:
            vehicle = connection.execute(
                "SELECT tire_size, rear_tire_size FROM vehicles WHERE brand = ? AND model = ? AND tire_size = ? ORDER BY rear_tire_size LIMIT 1",
                (brand, model, tire_size.upper()),
            ).fetchone()
        else:
            vehicle = connection.execute(
                "SELECT tire_size, rear_tire_size FROM vehicles WHERE brand = ? AND model = ? AND tire_size = ? AND rear_tire_size = ?",
                (brand, model, tire_size.upper(), rear_tire_size.upper()),
            ).fetchone()
        if vehicle is None:
            raise HTTPException(status_code=404, detail="등록된 차량 정보를 찾을 수 없습니다.")
        shops = connection.execute(
            "SELECT * FROM shops WHERE region = ? ORDER BY rating DESC, review_count DESC", (region,)
        ).fetchall()
        tire_products = connection.execute(
            "SELECT brand, name, unit_price FROM tire_products ORDER BY brand, name"
        ).fetchall()

    offers = []
    for shop in shops:
        for index, product in enumerate(tire_products):
            regional_adjustment = (shop["id"] % 3) * 3000
            unit_price = product["unit_price"] + regional_adjustment
            offers.append(
                {
                    "shop_id": shop["id"],
                    "shop_name": shop["name"],
                    "address": shop["address"],
                    "rating": shop["rating"],
                    "review_count": shop["review_count"],
                    "tire_brand": product["brand"],
                    "tire_name": product["name"],
                    "tire_size": vehicle["tire_size"],
                    "rear_tire_size": vehicle["rear_tire_size"],
                    "front_count": front_count,
                    "rear_count": rear_count,
                    "total_price": unit_price * (front_count + rear_count),
                    "unit_price": unit_price,
                    "installation_included": True,
                    "highlight": index == 1,
                }
            )
    return sorted(offers, key=lambda offer: (offer["total_price"], -offer["rating"]))


@app.post("/api/reservations", status_code=201)
def create_reservation(reservation: ReservationRequest):
    if not PHONE_PATTERN.fullmatch(reservation.phone):
        raise HTTPException(status_code=422, detail="휴대폰 번호 형식을 확인해 주세요.")
    if reservation.appointment_date < date.today():
        raise HTTPException(status_code=422, detail="오늘 이후 날짜를 선택해 주세요.")
    if reservation.front_count + reservation.rear_count == 0:
        raise HTTPException(status_code=422, detail="교체할 타이어 수량을 선택해 주세요.")
    rear_size = (reservation.rear_tire_size or reservation.tire_size).strip().upper()
    front_size = reservation.tire_size.strip().upper()
    with connect_db() as connection:
        shop = connection.execute("SELECT id FROM shops WHERE id = ?", (reservation.shop_id,)).fetchone()
        vehicle = connection.execute(
            "SELECT tire_size, rear_tire_size FROM vehicles WHERE brand = ? AND model = ? AND tire_size = ? AND rear_tire_size = ?",
            (reservation.brand, reservation.model, front_size, rear_size),
        ).fetchone()
        tire = connection.execute(
            "SELECT unit_price FROM tire_products WHERE brand || ' ' || name = ?",
            (reservation.tire_name,),
        ).fetchone()
        if shop is None or vehicle is None or tire is None:
            raise HTTPException(status_code=422, detail="매장 또는 차량 정보를 다시 확인해 주세요.")
        total_price = (tire["unit_price"] + (shop["id"] % 3) * 3000) * (reservation.front_count + reservation.rear_count)
        reservation_id = str(uuid4())
        connection.execute(
            """
            INSERT INTO reservations
                (id, customer_name, phone, shop_id, brand, model, tire_name, tire_size, rear_tire_size,
                 front_count, rear_count, appointment_date, total_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                reservation_id,
                reservation.customer_name,
                reservation.phone,
                reservation.shop_id,
                reservation.brand,
                reservation.model,
                reservation.tire_name,
                front_size,
                rear_size,
                reservation.front_count,
                reservation.rear_count,
                reservation.appointment_date.isoformat(),
                total_price,
            ),
        )
    return {
        "id": reservation_id,
        "qr_url": f"/api/reservations/{reservation_id}/qr",
        "total_price": total_price,
    }


@app.get("/api/reservations/{reservation_id}/qr")
def reservation_qr(reservation_id: str):
    with connect_db() as connection:
        row = connection.execute(
            "SELECT id, shop_id, brand, model, appointment_date FROM reservations WHERE id = ?",
            (reservation_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="예약 정보를 찾을 수 없습니다.")
    image = qrcode.make(f"TIREBOOM:{row['id']}")
    output = io.BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return StreamingResponse(output, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/qr")
def generate_qr(text: Annotated[str, Query(min_length=1, max_length=1500)]):
    image = qrcode.make(text)
    output = io.BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return StreamingResponse(output, media_type="image/png")


@app.post("/api/qr/read")
async def read_qr(file: UploadFile = File(...)):
    if file.content_type not in {"image/png", "image/jpeg", "image/webp", "image/bmp"}:
        raise HTTPException(status_code=415, detail="PNG, JPG, WEBP, BMP 이미지 파일만 읽을 수 있습니다.")
    content = await file.read(MAX_QR_IMAGE_BYTES + 1)
    if len(content) > MAX_QR_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="이미지는 5MB 이하로 업로드해 주세요.")
    try:
        image = Image.open(io.BytesIO(content))
        if image.width * image.height > MAX_QR_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail="이미지 해상도는 2천만 픽셀 이하로 업로드해 주세요.")
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=400, detail="이미지를 읽지 못했습니다. 다른 이미지로 시도해 주세요.") from exc
    results = zxingcpp.read_barcodes(image)
    values = [result.text for result in results if result.text]
    if not values:
        raise HTTPException(status_code=422, detail="이미지에서 QR 코드를 찾지 못했습니다.")
    return {"results": values}
