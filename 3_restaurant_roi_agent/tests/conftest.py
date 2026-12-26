from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from restaurant_roi.api.app import create_app  # noqa: E402
from restaurant_roi.calc_service import CalculationService  # noqa: E402
from restaurant_roi.config import Settings  # noqa: E402
from restaurant_roi.db import Database  # noqa: E402
from restaurant_roi.location import LocationService, MockProvider  # noqa: E402
from restaurant_roi.project_service import ProjectService  # noqa: E402

DEFAULT_PROFILE = {
    "budget": 300000,
    "experience": "first_timer",
    "involvement": "full_time",
    "risk_preference": "conservative",
    "city": "杭州",
    "category": "tea",
    "brand": "蜜雪冰城（示例）",
    "store_type": "mall",
    "area_sqm": 30,
}
DEFAULT_SCENARIO = {
    "site_id": "HZ-MALL-01",
    "store_type": "mall",
    "category": "tea",
    "area_sqm": 30,
    "budget": 300000,
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        location_provider="mock",
        llm_enabled=False,
        log_level="WARNING",
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def services(tmp_path: Path):
    db = Database(f"sqlite:///{(tmp_path / 'svc.db').as_posix()}")
    location = LocationService(MockProvider())
    calc = CalculationService(location)
    projects = ProjectService(location, calc)
    yield {"db": db, "location": location, "calc": calc, "projects": projects}
    db.dispose()


@pytest.fixture
def make_project(client):
    def _make(
        profile: dict | None = None,
        scenario: dict | None = None,
        *,
        name: str = "测试项目",
    ):
        prof = {**DEFAULT_PROFILE, **(profile or {})}
        sc = {**DEFAULT_SCENARIO, **(scenario or {})}
        resp = client.post(
            "/api/projects",
            json={"name": name, "profile": prof, "scenario": sc, "auto_calculate": True},
        )
        assert resp.status_code == 200, resp.text
        detail = resp.json()
        scenario_out = detail["scenarios"][0]
        latest = scenario_out["latest_version"]
        version_detail = client.get(f"/api/versions/{latest['id']}").json()
        return detail, scenario_out, version_detail, version_detail["result"]

    return _make
