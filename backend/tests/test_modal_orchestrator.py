import os
from unittest.mock import MagicMock, patch

os.environ["APP_ENV"] = "testing"
os.environ["WORKER_MODE"] = "mock"
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_modal_orch.db")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import SystemSetting, User, UserSetting
from app.services.modal_orchestrator import ModalOrchestrator
from app.utils.auth import create_access_token, get_password_hash


SQLALCHEMY_DATABASE_URL = "sqlite:///./test_modal_orch.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    admin = User(
        id="usr_modal_admin",
        username="modal_admin",
        email="modal_admin@example.com",
        hashed_password=get_password_hash("TestPass123!"),
        is_verified=True,
        is_approved=True,
        is_admin=True,
        api_key="ovg_live_testmodaladminkey1234567890",
    )
    db.add(admin)
    db.commit()
    db.close()

    def override_get_db():
        d = TestingSessionLocal()
        try:
            yield d
        finally:
            d.close()

    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("./test_modal_orch.db"):
        try:
            os.remove("./test_modal_orch.db")
        except Exception:
            pass


def test_modal_settings_roundtrip_and_worker_mode():
    client = TestClient(app)
    headers = {"Authorization": "Bearer ovg_live_testmodaladminkey1234567890"}

    # Update Modal credentials + switch worker_mode to 'modal'
    res = client.post(
        "/v1/settings",
        headers=headers,
        json={
            "worker_mode": "modal",
            "modal_token_id": "ak-test123456",
            "modal_token_secret": "as-secret987654",
            "modal_gpu": "L4",
        },
    )
    assert res.status_code == 200, res.text

    # Read back settings (secret must be masked as boolean configured=True)
    get_res = client.get("/v1/settings", headers=headers)
    assert get_res.status_code == 200
    body = get_res.json()
    assert body["worker_mode"] == "modal"
    assert body["modal_token_id"] == "ak-test123456"
    assert body["modal_token_secret_configured"] is True
    assert body["modal_gpu"] == "L4"

    # Verify DB SystemSetting was also synced for admin
    db = TestingSessionLocal()
    tid, tsec, app_name, gpu = ModalOrchestrator.get_credentials(db, "usr_modal_admin")
    db.close()
    assert tid == "ak-test123456"
    assert tsec == "as-secret987654"
    assert app_name == "omnivoice-modal-worker"
    assert gpu == "L4"


def test_modal_test_connection_endpoint():
    client = TestClient(app)
    headers = {"Authorization": "Bearer ovg_live_testmodaladminkey1234567890"}

    with patch.object(
        ModalOrchestrator,
        "test_connection",
        return_value={"success": True, "deployed": True, "message": "Kết nối Modal thành công!"},
    ) as mock_test:
        res = client.post("/v1/settings/test-modal", headers=headers)
        assert res.status_code == 200
        assert res.json()["success"] is True
        assert res.json()["deployed"] is True
        mock_test.assert_called_once()


def test_modal_sync_env_credentials():
    db = TestingSessionLocal()
    orig_id, orig_sec = settings.MODAL_TOKEN_ID, settings.MODAL_TOKEN_SECRET
    try:
        settings.MODAL_TOKEN_ID = "ak-envsync001"
        settings.MODAL_TOKEN_SECRET = "as-envsec001"
        assert ModalOrchestrator.sync_env_credentials(db) is True
        tid, tsec, _, _ = ModalOrchestrator.get_credentials(db, "usr_modal_admin")
        assert tid == "ak-envsync001"
        assert tsec == "as-envsec001"
        # Second call with unchanged env must be a no-op
        assert ModalOrchestrator.sync_env_credentials(db) is False
    finally:
        settings.MODAL_TOKEN_ID = orig_id
        settings.MODAL_TOKEN_SECRET = orig_sec
        db.close()


def test_admin_settings_supports_modal_and_auto_modes():
    client = TestClient(app)
    jwt_tok = create_access_token({"sub": "modal_admin"})
    headers = {"Authorization": f"Bearer {jwt_tok}"}

    for mode in ("modal", "auto", "kaggle", "mock"):
        r = client.post("/v1/admin/settings", headers=headers, json={"worker_mode": mode, "modal_gpu": "L4"})
        assert r.status_code == 200, r.text

    gr = client.get("/v1/admin/settings", headers=headers)
    assert gr.status_code == 200
    assert gr.json()["worker_mode"] == "mock"
    assert gr.json()["modal_gpu"] == "L4"
