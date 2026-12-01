"""REST API testleri: kimlik doğrulama, yetki, özet, detay, rapor."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.ingest import ingest_sample
from app.schemas import AlarmReport, Measurement, TelemetrySampleIn

from .conftest import bearer, login


def sample(ts: datetime, temperature: float = 735.0, status: str = "heating") -> TelemetrySampleIn:
    return TelemetrySampleIn(
        furnace="ergitme-01",
        factory="istanbul-1",
        gateway_id="gw-test",
        ts=ts,
        seq=1,
        measurements=[
            Measurement(tag="temperature", value=temperature, unit="°C"),
            Measurement(tag="target_temperature", value=750.0, unit="°C"),
            Measurement(tag="gas_flow", value=10.0, unit="m³/h"),
            Measurement(tag="gas_total_m3", value=1000.0 + temperature, unit="m³"),
            Measurement(tag="energy_kwh", value=9700.0 + temperature, unit="kWh"),
            Measurement(tag="burner", value=True),
            Measurement(tag="status", value=status),
        ],
        alarms=[],
    )


async def seed_history(session_factory):
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        for index in range(30):
            await ingest_sample(session, sample(now - timedelta(minutes=30 - index), 700 + index))
        await session.commit()


async def test_giris_ve_hatali_sifre(client):
    token = await login(client)
    assert token
    response = await client.post(
        "/api/auth/login", json={"username": "admin", "password": "yanlis"}
    )
    assert response.status_code == 401


async def test_token_olmadan_401(client):
    assert (await client.get("/api/overview")).status_code == 401
    assert (await client.get("/api/furnaces")).status_code == 401


async def test_overview_ve_detay(client, session_factory):
    await seed_history(session_factory)
    token = await login(client)

    overview = await client.get("/api/overview", headers=bearer(token))
    assert overview.status_code == 200
    body = overview.json()
    assert body["kpis"]["furnace_total"] == 1
    assert body["furnaces"][0]["code"] == "ergitme-01"
    assert body["furnaces"][0]["live"]["temperature"] is not None
    assert body["furnaces"][0]["today"]["samples"] > 0

    detail = await client.get("/api/furnaces/ergitme-01", headers=bearer(token))
    assert detail.status_code == 200
    assert detail.json()["code"] == "ergitme-01"
    assert detail.json()["gateway"]["gateway_id"] == "gw-test"

    missing = await client.get("/api/furnaces/olmayan", headers=bearer(token))
    assert missing.status_code == 404


async def test_seri_ve_rapor(client, session_factory):
    await seed_history(session_factory)
    token = await login(client)

    series = await client.get(
        "/api/furnaces/ergitme-01/series?metric=temperature&minutes=60",
        headers=bearer(token),
    )
    assert series.status_code == 200
    payload = series.json()
    assert payload["metric"] == "temperature"
    assert len(payload["series"]) >= 1
    assert payload["unit"] == "°C"

    bad_metric = await client.get(
        "/api/furnaces/ergitme-01/series?metric=" + "x" * 60, headers=bearer(token)
    )
    assert bad_metric.status_code == 400

    report = await client.get("/api/reports/daily?days=2", headers=bearer(token))
    assert report.status_code == 200
    body = report.json()
    assert body["furnace_count"] == 1
    assert len(body["days"]) == 2
    assert body["totals"]["gas_m3"] >= 0


async def test_yetki_operator_hedef_degistiremez(client, session_factory):
    token = await login(client, "operator", "operator123")
    denied = await client.patch(
        "/api/furnaces/ergitme-01",
        json={"target_temperature": 760},
        headers=bearer(token),
    )
    assert denied.status_code == 403

    admin_token = await login(client)
    allowed = await client.patch(
        "/api/furnaces/ergitme-01",
        json={"target_temperature": 760},
        headers=bearer(admin_token),
    )
    assert allowed.status_code == 200
    assert allowed.json()["plan_target_temperature"] == 760


async def test_alarm_onayi(client, session_factory):
    async with session_factory() as session:
        await ingest_sample(
            session,
            TelemetrySampleIn(
                furnace="ergitme-01",
                factory="istanbul-1",
                ts=datetime.now(timezone.utc),
                measurements=[Measurement(tag="temperature", value=800, unit="°C")],
                alarms=[AlarmReport(code="OVER_TEMPERATURE", severity="critical", message="Sıcaklık yüksek")],
            ),
        )
        await session.commit()

    token = await login(client)
    alarms = await client.get("/api/alarms?open=true", headers=bearer(token))
    assert alarms.status_code == 200
    rows = alarms.json()
    assert len(rows) == 1
    alarm_id = rows[0]["id"]

    ack = await client.post(f"/api/alarms/{alarm_id}/ack", headers=bearer(token))
    assert ack.status_code == 200
    assert ack.json()["acknowledged_by"] == "admin"
    assert ack.json()["is_open"] is True  # onay, alarmı kapatmaz (fiziksel durum sürer)


async def test_saglik_ucu(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"]["ok"] is True
    assert "mqtt" in body


async def test_kullanici_listesi_admin_only(client):
    operator_token = await login(client, "operator", "operator123")
    assert (await client.get("/api/users", headers=bearer(operator_token))).status_code == 403

    admin_token = await login(client)
    users = await client.get("/api/users", headers=bearer(admin_token))
    assert users.status_code == 200
    assert {user["username"] for user in users.json()} == {"admin", "operator"}

    created = await client.post(
        "/api/users",
        json={"username": "mudur", "password": "mudur123", "role": "manager", "full_name": "Müdür"},
        headers=bearer(admin_token),
    )
    assert created.status_code == 201
    assert created.json()["role"] == "manager"


async def test_oauth2_form_ile_token_alinir(client):
    """Swagger 'Authorize' penceresi form-urlencoded gönderir; bu akış çalışmalı."""
    response = await client.post(
        "/api/auth/token",
        data={"username": "admin", "password": "admin123", "grant_type": "password"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["username"] == "admin"

    overview = await client.get("/api/overview", headers=bearer(body["access_token"]))
    assert overview.status_code == 200

    wrong = await client.post(
        "/api/auth/token", data={"username": "admin", "password": "yanlis"}
    )
    assert wrong.status_code == 401


async def test_acikapi_guvenlik_semasi(client):
    """Swagger'ın gördüğü şema: OAuth2 password flow /api/auth/token'a işaret eder."""
    schema = (await client.get("/openapi.json")).json()
    flows = schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]
    assert flows["password"]["tokenUrl"] == "/api/auth/token"
    operation = schema["paths"]["/api/overview"]["get"]
    assert operation.get("security") == [{"OAuth2PasswordBearer": []}]
