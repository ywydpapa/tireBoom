import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

TEMP_DATABASE = tempfile.TemporaryDirectory()
os.environ["TIREBOOM_DATABASE"] = str(Path(TEMP_DATABASE.name) / "test.db")

from fastapi.testclient import TestClient

import main
from main import app


class TireBoomApiTests(unittest.TestCase):
    def setUp(self):
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

    @classmethod
    def tearDownClass(cls):
        TEMP_DATABASE.cleanup()

    def test_login_register_vehicle_and_multiple_tire_sizes(self):
        unauthenticated = self.client.post(
            "/api/vehicles",
            json={"brand": "기아자동차", "model": "K5", "tire_size": "225/45R18"},
        )
        self.assertEqual(unauthenticated.status_code, 401)

        registration = self.client.post(
            "/api/auth/register",
            json={"display_name": "홍길동", "email": "  Driver@Example.com ", "password": "secure-pass-123"},
        )
        self.assertEqual(registration.status_code, 201)
        self.assertEqual(registration.json()["user"]["email"], "driver@example.com")
        self.assertNotIn("password", registration.json()["user"])
        self.assertFalse(registration.json()["user"]["is_admin"])
        self.assertEqual(self.client.get("/api/auth/me").json()["user"]["display_name"], "홍길동")

        vehicle = {"brand": "기아자동차", "model": "K5", "tire_size": " 225/45r18 "}
        saved = self.client.post("/api/vehicles", json=vehicle)
        self.assertEqual(saved.status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/tire-products",
                json={"brand": "테스트", "name": "관리자 상품", "unit_price": 99000},
            ).status_code,
            403,
        )

        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        admin_credentials = json.loads(
            (Path(main.DATABASE_PATH).with_name(".admin-credentials")).read_text(encoding="utf-8")
        )
        admin_login = self.client.post("/api/auth/login", json=admin_credentials)
        self.assertEqual(admin_login.status_code, 200)
        self.assertTrue(admin_login.json()["user"]["is_admin"])

        saved = self.client.post("/api/vehicles", json=vehicle)
        self.assertEqual(saved.status_code, 201)
        self.assertEqual(saved.json()["tire_size"], "225/45R18")
        self.assertEqual(saved.json()["rear_tire_size"], "225/45R18")
        duplicate = self.client.post("/api/vehicles", json=vehicle)
        self.assertEqual(duplicate.status_code, 409)

        staggered_vehicle = {
            "brand": "BMW",
            "model": "3시리즈",
            "tire_size": "225/45R18",
            "rear_tire_size": " 255/40r18 ",
        }
        staggered_saved = self.client.post("/api/vehicles", json=staggered_vehicle)
        self.assertEqual(staggered_saved.status_code, 201)
        self.assertEqual(staggered_saved.json()["tire_size"], "225/45R18")
        self.assertEqual(staggered_saved.json()["rear_tire_size"], "255/40R18")

        staggered_offers = self.client.get(
            "/api/tires",
            params={
                "brand": "BMW",
                "model": "3시리즈",
                "tire_size": "225/45R18",
                "rear_tire_size": "255/40R18",
                "region": "서울",
            },
        )
        self.assertEqual(staggered_offers.status_code, 200)
        self.assertTrue(
            all(
                offer["tire_size"] == "225/45R18" and offer["rear_tire_size"] == "255/40R18"
                for offer in staggered_offers.json()
            )
        )
        staggered_offer = staggered_offers.json()[0]
        staggered_reservation = self.client.post(
            "/api/reservations",
            json={
                "customer_name": "김철수",
                "phone": "010-9876-5432",
                "shop_id": staggered_offer["shop_id"],
                "brand": "BMW",
                "model": "3시리즈",
                "tire_name": f"{staggered_offer['tire_brand']} {staggered_offer['tire_name']}",
                "tire_size": "225/45R18",
                "rear_tire_size": "255/40R18",
                "front_count": 2,
                "rear_count": 2,
                "appointment_date": date.today().isoformat(),
            },
        )
        self.assertEqual(staggered_reservation.status_code, 201)

        product = {"brand": "테스트 브랜드", "name": "관리자 전용 상품", "unit_price": 99000}
        registered_product = self.client.post("/api/tire-products", json=product)
        self.assertEqual(registered_product.status_code, 201)
        duplicate_product = self.client.post("/api/tire-products", json=product)
        self.assertEqual(duplicate_product.status_code, 409)

        sizes = self.client.get("/api/models", params={"brand": "기아자동차"}).json()
        self.assertEqual(
            {item["tire_size"] for item in sizes if item["model"] == "K5"},
            {"215/55R17", "225/45R18"},
        )
        offers = self.client.get(
            "/api/tires",
            params={
                "brand": "기아자동차",
                "model": "K5",
                "tire_size": "225/45R18",
                "region": "부산",
            },
        )
        self.assertEqual(offers.status_code, 200)
        self.assertTrue(all(offer["tire_size"] == "225/45R18" for offer in offers.json()))
        admin_offer = next(offer for offer in offers.json() if offer["tire_name"] == "관리자 전용 상품")
        self.assertEqual(admin_offer["tire_brand"], "테스트 브랜드")
        self.assertEqual(admin_offer["total_price"], 420000)

        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.assertIsNone(self.client.get("/api/auth/me").json()["user"])
        login = self.client.post(
            "/api/auth/login",
            json={"email": "DRIVER@example.com", "password": "secure-pass-123"},
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.json()["user"]["email"], "driver@example.com")
        self.assertFalse(login.json()["user"]["is_admin"])
        self.assertEqual(self.client.post("/api/vehicles", json=vehicle).status_code, 403)
        wrong_password = self.client.post(
            "/api/auth/login",
            json={"email": "driver@example.com", "password": "incorrect-password"},
        )
        self.assertEqual(wrong_password.status_code, 401)

    def test_migrates_existing_vehicle_catalog_to_allow_multiple_sizes(self):
        with tempfile.TemporaryDirectory() as folder:
            old_database_path = main.DATABASE_PATH
            main.DATABASE_PATH = Path(folder) / "legacy.db"
            try:
                connection = sqlite3.connect(main.DATABASE_PATH)
                try:
                    connection.execute(
                        """
                        CREATE TABLE vehicles (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            brand TEXT NOT NULL,
                            model TEXT NOT NULL,
                            tire_size TEXT NOT NULL,
                            UNIQUE(brand, model)
                        )
                        """
                    )
                    connection.execute(
                        "INSERT INTO vehicles (brand, model, tire_size) VALUES (?, ?, ?)",
                        ("기아자동차", "K5", "215/55R17"),
                    )
                    connection.execute(
                        """
                        CREATE TABLE users (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            email TEXT NOT NULL UNIQUE,
                            display_name TEXT NOT NULL,
                            password_hash TEXT NOT NULL,
                            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                        )
                        """
                    )
                    connection.execute(
                        "INSERT INTO users (email, display_name, password_hash) VALUES (?, ?, ?)",
                        ("existing@example.com", "기존 사용자", "hashed-placeholder"),
                    )
                    connection.commit()
                finally:
                    connection.close()

                main.initialize_database()
                main.ensure_bootstrap_admin()
                with main.connect_db() as connection:
                    connection.execute(
                        "INSERT INTO vehicles (brand, model, tire_size) VALUES (?, ?, ?)",
                        ("기아자동차", "K5", "225/45R18"),
                    )
                    sizes = connection.execute(
                        "SELECT tire_size FROM vehicles WHERE brand = ? AND model = ? ORDER BY tire_size",
                        ("기아자동차", "K5"),
                    ).fetchall()
                    existing_user = connection.execute(
                        "SELECT role FROM users WHERE email = ?", ("existing@example.com",)
                    ).fetchone()
                    admin_count = connection.execute(
                        "SELECT COUNT(*) FROM users WHERE role = 'admin'"
                    ).fetchone()[0]
                self.assertEqual([row["tire_size"] for row in sizes], ["215/55R17", "225/45R18"])
                self.assertEqual(existing_user["role"], "user")
                self.assertEqual(admin_count, 1)
            finally:
                main.DATABASE_PATH = old_database_path

    def test_vehicle_search_reservation_and_qr_round_trip(self):
        models = self.client.get("/api/models", params={"brand": "기아자동차"})
        self.assertEqual(models.status_code, 200)
        k5 = next(vehicle for vehicle in models.json() if vehicle["model"] == "K5")

        offers = self.client.get(
            "/api/tires",
            params={
                "brand": "기아자동차",
                "model": "K5",
                "region": "부산",
                "front_count": 2,
                "rear_count": 2,
            },
        )
        self.assertEqual(offers.status_code, 200)
        offer = offers.json()[0]

        reservation = self.client.post(
            "/api/reservations",
            json={
                "customer_name": "홍길동",
                "phone": "010-1234-5678",
                "shop_id": offer["shop_id"],
                "brand": "기아자동차",
                "model": "K5",
                "tire_name": f"{offer['tire_brand']} {offer['tire_name']}",
                "tire_size": k5["tire_size"],
                "front_count": 2,
                "rear_count": 2,
                "appointment_date": date.today().isoformat(),
            },
        )
        self.assertEqual(reservation.status_code, 201)
        self.assertEqual(reservation.json()["total_price"], offer["total_price"])

        qr_image = self.client.get(reservation.json()["qr_url"])
        self.assertEqual(qr_image.status_code, 200)
        self.assertEqual(qr_image.headers["content-type"], "image/png")
        qr_read = self.client.post(
            "/api/qr/read",
            files={"file": ("reservation.png", qr_image.content, "image/png")},
        )
        self.assertEqual(qr_read.status_code, 200)
        self.assertEqual(qr_read.json()["results"], [f"TIREBOOM:{reservation.json()['id']}"])

        generated_qr = self.client.get("/api/qr", params={"text": "https://tireboom.local/demo"})
        self.assertEqual(generated_qr.status_code, 200)
        generated_read = self.client.post(
            "/api/qr/read",
            files={"file": ("link.png", generated_qr.content, "image/png")},
        )
        self.assertEqual(generated_read.json()["results"], ["https://tireboom.local/demo"])

    def test_rejects_invalid_phone_and_empty_tire_selection(self):
        invalid_phone = self.client.post(
            "/api/reservations",
            json={
                "customer_name": "홍길동",
                "phone": "not-a-phone",
                "shop_id": 1,
                "brand": "기아자동차",
                "model": "K5",
                "tire_name": "금호타이어 솔루스 TA21",
                "tire_size": "215/55R17",
                "front_count": 2,
                "rear_count": 2,
                "appointment_date": date.today().isoformat(),
            },
        )
        self.assertEqual(invalid_phone.status_code, 422)

        empty_search = self.client.get(
            "/api/tires",
            params={
                "brand": "기아자동차",
                "model": "K5",
                "region": "부산",
                "front_count": 0,
                "rear_count": 0,
            },
        )
        self.assertEqual(empty_search.status_code, 422)
