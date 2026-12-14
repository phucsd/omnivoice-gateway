"""
Modal Serverless GPU Orchestrator for OmniVoice On-Demand Gateway.

Manages Modal authentication (`MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET`),
one-click programmatic deployment of `modal_worker_app.py` (with GPU Memory Snapshot),
and low-latency (<80ms) `.spawn()` dispatch of `OmniVoiceModalWorker.drain_queue`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from typing import Optional, Tuple

from app.config import settings


class ModalOrchestrator:
    HEARTBEAT_TIMEOUT_SECONDS = 75
    AUTO_FALLBACK_KAGGLE_QUEUED_SECONDS = 25.0

    _runner_thread: Optional[threading.Thread] = None
    _runner_stop_event: Optional[threading.Event] = None
    _wake_event = threading.Event()
    _dispatch_lock = threading.Lock()
    _deploy_lock = threading.Lock()
    _last_spawn_at: dict[str, float] = {}
    _last_known_public_url: str = ""
    _auto_deployed_once: bool = False

    @staticmethod
    def _read_local_modal_toml() -> Tuple[str, str]:
        """Fallback to active profile in ~/.modal.toml during local development if DB/env are unset."""
        toml_path = os.path.expanduser("~/.modal.toml")
        if not os.path.exists(toml_path):
            return "", ""
        try:
            profiles: dict[str, dict[str, str]] = {}
            curr = ""
            with open(toml_path, "r", encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("[") and line.endswith("]"):
                        curr = line[1:-1].strip()
                        profiles.setdefault(curr, {})
                    elif "=" in line and curr:
                        k, v = line.split("=", 1)
                        profiles[curr][k.strip()] = v.strip().strip('"').strip("'")
            for prof in profiles.values():
                if prof.get("active", "").lower() == "true":
                    return prof.get("token_id", ""), prof.get("token_secret", "")
            for prof in profiles.values():
                if prof.get("token_id") and prof.get("token_secret"):
                    return prof.get("token_id", ""), prof.get("token_secret", "")
        except Exception:
            pass
        return "", ""

    @staticmethod
    def sync_env_credentials(db) -> bool:
        """Propagates updated MODAL_TOKEN_ID / MODAL_TOKEN_SECRET env secrets into SystemSetting & admin UserSetting."""
        from app.models import SystemSetting, User, UserSetting
        from app.utils.ids import generate_id

        env_id = (settings.MODAL_TOKEN_ID or "").strip()
        env_sec = (settings.MODAL_TOKEN_SECRET or "").strip()
        if not env_id or not env_sec:
            return False

        marker = db.query(SystemSetting).filter(SystemSetting.key == "last_synced_env_modal_token_id").first()
        fingerprint = f"{env_id}:{env_sec[:8]}"
        if marker and (marker.value or "").strip() == fingerprint:
            return False

        def _upsert_sys(k: str, v: str):
            row = db.query(SystemSetting).filter(SystemSetting.key == k).first()
            if row:
                row.value = v
            else:
                db.add(SystemSetting(key=k, value=v))

        _upsert_sys("modal_token_id", env_id)
        _upsert_sys("modal_token_secret", env_sec)
        if (settings.MODAL_GPU or "").strip():
            _upsert_sys("modal_gpu", settings.MODAL_GPU.strip())
        if (settings.MODAL_APP_NAME or "").strip():
            _upsert_sys("modal_app_name", settings.MODAL_APP_NAME.strip())

        for adm in db.query(User).filter(User.is_admin == True).all():
            for k, v in (("modal_token_id", env_id), ("modal_token_secret", env_sec)):
                urow = db.query(UserSetting).filter(UserSetting.user_id == adm.id, UserSetting.key == k).first()
                if urow:
                    urow.value = v
                else:
                    db.add(UserSetting(id=generate_id("us"), user_id=adm.id, key=k, value=v))

        _upsert_sys("last_synced_env_modal_token_id", fingerprint)
        db.commit()
        print("[ModalOrchestrator] Synced MODAL_TOKEN_ID/SECRET environment secrets to DB settings.")
        return True

    @classmethod
    def get_credentials(cls, db=None, user_id: Optional[str] = None) -> Tuple[str, str, str, str]:
        """Resolves (modal_token_id, modal_token_secret, modal_app_name, modal_gpu)."""
        token_id = (settings.MODAL_TOKEN_ID or "").strip()
        token_secret = (settings.MODAL_TOKEN_SECRET or "").strip()
        app_name = (settings.MODAL_APP_NAME or "omnivoice-modal-worker").strip()
        modal_gpu = (settings.MODAL_GPU or "L4").strip()

        own_db = False
        if db is None:
            from app.database import SessionLocal

            db = SessionLocal()
            own_db = True

        try:
            from app.models import SystemSetting, UserSetting

            for key_name, target in (
                ("modal_token_id", "id"),
                ("modal_token_secret", "sec"),
                ("modal_app_name", "app"),
                ("modal_gpu", "gpu"),
            ):
                s_row = db.query(SystemSetting).filter(SystemSetting.key == key_name).first()
                val = s_row.value.strip() if (s_row and s_row.value and s_row.value.strip()) else ""
                if user_id:
                    u_row = (
                        db.query(UserSetting)
                        .filter(UserSetting.user_id == user_id, UserSetting.key == key_name)
                        .first()
                    )
                    if u_row and u_row.value and u_row.value.strip():
                        val = u_row.value.strip()
                if val:
                    if target == "id":
                        token_id = val
                    elif target == "sec":
                        token_secret = val
                    elif target == "app":
                        app_name = val
                    elif target == "gpu":
                        modal_gpu = val
        except Exception as e:
            print(f"[ModalOrchestrator] Notice reading Modal settings from DB: {e}")
        finally:
            if own_db:
                db.close()

        if (not token_id or not token_secret) and os.environ.get("APP_ENV") != "testing":
            local_id, local_sec = cls._read_local_modal_toml()
            if local_id and local_sec:
                token_id = token_id or local_id
                token_secret = token_secret or local_sec

        if modal_gpu.upper() in ("T4", "L4", "A10G", "A100"):
            modal_gpu = modal_gpu.upper()
        else:
            modal_gpu = "L4"

        return token_id, token_secret, (app_name or "omnivoice-modal-worker"), modal_gpu

    @classmethod
    def is_configured(cls, db=None, user_id: Optional[str] = None) -> bool:
        tid, tsec, _, _ = cls.get_credentials(db, user_id)
        return bool(tid and tsec)

    @classmethod
    def get_effective_worker_mode(cls, db=None) -> str:
        own_db = False
        if db is None:
            from app.database import SessionLocal

            db = SessionLocal()
            own_db = True
        try:
            if os.environ.get("APP_ENV") == "testing":
                return settings.WORKER_MODE
            from app.models import SystemSetting

            row = db.query(SystemSetting).filter(SystemSetting.key == "worker_mode").first()
            if row and row.value and row.value.strip() in ("mock", "kaggle", "modal", "auto"):
                return row.value.strip()
        except Exception:
            pass
        finally:
            if own_db:
                db.close()
        return settings.WORKER_MODE if settings.WORKER_MODE in ("mock", "kaggle", "modal", "auto") else "kaggle"

    @classmethod
    def resolve_public_gateway_url(cls, explicit_url: Optional[str] = None) -> str:
        if settings.PUBLIC_API_BASE_URL and settings.PUBLIC_API_BASE_URL.strip():
            return settings.PUBLIC_API_BASE_URL.strip().rstrip("/")
        if os.environ.get("SPACE_HOST"):
            return f"https://{os.environ['SPACE_HOST'].strip()}".rstrip("/")
        if settings.API_BASE_URL and settings.API_BASE_URL.strip().startswith("https://"):
            return settings.API_BASE_URL.strip().rstrip("/")
        if explicit_url and explicit_url.strip().startswith("http"):
            cand = explicit_url.strip().rstrip("/")
            if "127.0.0.1" not in cand and "localhost" not in cand:
                cls._last_known_public_url = cand
                return cand
        if cls._last_known_public_url:
            return cls._last_known_public_url
        return "https://phucsd-oloka-voice-studio.hf.space"

    @classmethod
    def test_connection(cls, db=None, user_id: Optional[str] = None) -> dict:
        token_id, token_secret, app_name, modal_gpu = cls.get_credentials(db, user_id)
        if not token_id or not token_secret:
            return {
                "success": False,
                "deployed": False,
                "message": "Chưa cấu hình Modal Token ID (ak-...) hoặc Modal Token Secret (as-...).",
            }
        try:
            import modal

            client = modal.Client.from_credentials(token_id, token_secret)
            deployed = False
            try:
                worker_cls = modal.Cls.from_name(app_name, "OmniVoiceModalWorker", client=client)
                worker_cls.hydrate(client=client)
                deployed = True
            except Exception as hyd_err:
                err_low = str(hyd_err).lower()
                if "unauthenticated" in err_low or "invalid token" in err_low or "permission" in err_low:
                    return {
                        "success": False,
                        "deployed": False,
                        "message": f"Xác thực Modal thất bại: {hyd_err}",
                    }
                deployed = False

            if deployed:
                return {
                    "success": True,
                    "deployed": True,
                    "message": f"Kết nối Modal thành công! Worker '{app_name}' ({modal_gpu} GPU Snapshot) đã sẵn sàng.",
                }
            return {
                "success": True,
                "deployed": False,
                "message": (
                    f"Xác thực Modal Token hợp lệ! Chưa thấy App '{app_name}' — "
                    "hãy bấm 'Triển khai Worker lên Modal' để kích hoạt GPU Snapshot."
                ),
            }
        except Exception as e:
            return {
                "success": False,
                "deployed": False,
                "message": f"Lỗi kiểm tra kết nối Modal: {e}",
            }

    @classmethod
    def deploy_worker(cls, db=None, user_id: Optional[str] = None) -> dict:
        """Deploys `modal_worker_app.py` to the user's Modal workspace with GPU Memory Snapshot enabled."""
        token_id, token_secret, app_name, modal_gpu = cls.get_credentials(db, user_id)
        if not token_id or not token_secret:
            return {
                "success": False,
                "message": "Vui lòng nhập Modal Token ID và Modal Token Secret trước khi triển khai.",
            }

        app_script = os.path.abspath(os.path.join(os.path.dirname(__file__), "modal_worker_app.py"))
        if not os.path.exists(app_script):
            return {"success": False, "message": f"Không tìm thấy tệp nguồn Modal Worker: {app_script}"}

        env = os.environ.copy()
        env["MODAL_TOKEN_ID"] = token_id
        env["MODAL_TOKEN_SECRET"] = token_secret
        env["OMNIVOICE_MODAL_APP_NAME"] = app_name
        env["OMNIVOICE_MODAL_GPU"] = modal_gpu
        env["PYTHONUTF8"] = "1"

        with cls._deploy_lock:
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "modal", "deploy", app_script],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
                stdout_clean = (proc.stdout or "").strip()
                stderr_clean = (proc.stderr or "").strip()
                if proc.returncode == 0:
                    cls._auto_deployed_once = True
                    url = "https://modal.com/apps"
                    for line in stdout_clean.splitlines():
                        if "https://modal.com/apps/" in line:
                            idx = line.find("https://modal.com/apps/")
                            url = line[idx:].split()[0].strip()
                            break
                    return {
                        "success": True,
                        "message": f"Đã triển khai Modal GPU Worker ({modal_gpu} + GPU Memory Snapshot) thành công!",
                        "url": url,
                        "app_name": app_name,
                        "gpu": modal_gpu,
                    }
                err_msg = stderr_clean or stdout_clean or f"Exit code {proc.returncode}"
                return {
                    "success": False,
                    "message": f"Lỗi triển khai lên Modal: {err_msg[-500:]}",
                }
            except Exception as e:
                return {
                    "success": False,
                    "message": f"Lỗi hệ thống khi gọi Modal Deploy: {e}",
                }

    @classmethod
    def spawn_worker_for_queue(
        cls,
        db=None,
        user_id: Optional[str] = None,
        worker_id: str = "modal_1",
        public_api_url: Optional[str] = None,
        force: bool = False,
    ) -> bool:
        """Spawns `OmniVoiceModalWorker.drain_queue` asynchronously (<80ms) on Modal."""
        if os.environ.get("APP_ENV") == "testing":
            return False

        now = time.monotonic()
        with cls._dispatch_lock:
            last_t = cls._last_spawn_at.get(worker_id, 0.0)
            if not force and (now - last_t) < 2.5:
                return True
            cls._last_spawn_at[worker_id] = now

        token_id, token_secret, app_name, modal_gpu = cls.get_credentials(db, user_id)
        if not token_id or not token_secret:
            return False

        gateway_url = cls.resolve_public_gateway_url(public_api_url)
        worker_token = settings.WORKER_TOKEN

        def _bg_spawn():
            try:
                import modal

                client = modal.Client.from_credentials(token_id, token_secret)
                try:
                    worker_cls = modal.Cls.from_name(app_name, "OmniVoiceModalWorker", client=client)
                    worker_cls().drain_queue.spawn(
                        gateway_url=gateway_url,
                        worker_token=worker_token,
                        worker_id=worker_id,
                    )
                except Exception as first_err:
                    err_low = str(first_err).lower()
                    if ("not found" in err_low or "not deployed" in err_low) and not cls._auto_deployed_once:
                        print(f"[ModalOrchestrator] App '{app_name}' not deployed yet; auto-deploying once...")
                        dep = cls.deploy_worker(user_id=user_id)
                        if dep.get("success"):
                            worker_cls = modal.Cls.from_name(app_name, "OmniVoiceModalWorker", client=client)
                            worker_cls().drain_queue.spawn(
                                gateway_url=gateway_url,
                                worker_token=worker_token,
                                worker_id=worker_id,
                            )
                        else:
                            raise RuntimeError(dep.get("message") or str(first_err))
                    else:
                        raise
                print(
                    f"[ModalOrchestrator] Dispatched Modal GPU worker ({worker_id}, gpu={modal_gpu}) -> {gateway_url}",
                    flush=True,
                )
            except Exception as sp_err:
                print(f"[ModalOrchestrator] Error spawning Modal worker ({worker_id}): {sp_err}", flush=True)
                with cls._dispatch_lock:
                    cls._last_spawn_at.pop(worker_id, None)

        threading.Thread(target=_bg_spawn, daemon=True).start()
        return True

    @classmethod
    def notify_new_job(cls, public_api_url: Optional[str] = None, user_id: Optional[str] = None) -> None:
        if public_api_url:
            cls.resolve_public_gateway_url(public_api_url)
        mode = cls.get_effective_worker_mode()
        if mode == "modal":
            # Immediate zero-wait spawn (<1ms thread handoff) without waiting for background loop tick!
            cls.spawn_worker_for_queue(user_id=user_id, worker_id="modal_1", public_api_url=public_api_url)
        if cls._wake_event:
            cls._wake_event.set()

    @classmethod
    def ensure_worker_running(cls, db=None, public_api_url: Optional[str] = None, user_id: Optional[str] = None) -> None:
        if os.environ.get("APP_ENV") == "testing":
            return
        mode = cls.get_effective_worker_mode(db)
        if mode in ("modal", "auto"):
            cls.start_queue_runner()
            cls.notify_new_job(public_api_url=public_api_url, user_id=user_id)

    @classmethod
    def start_queue_runner(cls) -> None:
        if os.environ.get("APP_ENV") == "testing":
            return
        if cls._runner_thread and cls._runner_thread.is_alive():
            return
        cls._runner_stop_event = threading.Event()
        cls._runner_thread = threading.Thread(target=cls._queue_loop, daemon=True)
        cls._runner_thread.start()
        print("[ModalOrchestrator] Queue runner background thread started.")

    @classmethod
    def stop_queue_runner(cls) -> None:
        if cls._runner_stop_event:
            cls._runner_stop_event.set()
        if cls._wake_event:
            cls._wake_event.set()
        if cls._runner_thread:
            cls._runner_thread.join(timeout=5)

    @classmethod
    def _queue_loop(cls) -> None:
        from app.database import SessionLocal
        from app.models import TTSJob, WorkerSession
        from app.services.kaggle_orchestrator import KaggleOrchestrator

        while cls._runner_stop_event and not cls._runner_stop_event.is_set():
            db = SessionLocal()
            try:
                mode = cls.get_effective_worker_mode(db)
                if mode in ("modal", "auto") and cls.is_configured(db):
                    # Recover any dead worker sessions (75s heartbeat timeout)
                    KaggleOrchestrator._recover_dead_worker_sessions(db)

                    now_utc = datetime.utcnow()
                    hb_cutoff = now_utc - timedelta(seconds=cls.HEARTBEAT_TIMEOUT_SECONDS)

                    if mode == "modal":
                        pending = (
                            db.query(TTSJob)
                            .filter(TTSJob.status.in_(["queued", "starting_worker", "queued_kaggle"]))
                            .order_by(TTSJob.created_at.asc())
                            .all()
                        )
                        if pending:
                            busy_modal = (
                                db.query(WorkerSession)
                                .filter(
                                    WorkerSession.worker_id.in_(["modal_1", "modal_2"]),
                                    WorkerSession.status.in_(["ready", "busy", "loading_model"]),
                                    WorkerSession.last_heartbeat_at >= hb_cutoff,
                                )
                                .all()
                            )
                            busy_ids = {s.worker_id for s in busy_modal}
                            if "modal_1" not in busy_ids:
                                first_j = pending[0]
                                if first_j.status == "queued":
                                    first_j.status = "starting_worker"
                                    first_j.message = "Đang đánh thức Modal Serverless GPU (Snapshot ~3s)..."
                                    first_j.progress = 20
                                    db.commit()
                                cls.spawn_worker_for_queue(
                                    db=db,
                                    user_id=first_j.user_id,
                                    worker_id="modal_1",
                                )
                            elif len(pending) >= 2 and "modal_2" not in busy_ids:
                                cls.spawn_worker_for_queue(
                                    db=db,
                                    user_id=pending[1].user_id,
                                    worker_id="modal_2",
                                )

                    elif mode == "auto":
                        # Smart Hybrid: rescue jobs stuck waiting for Kaggle > 25s (or immediately if Kaggle unconfigured)
                        has_live_kaggle = KaggleOrchestrator.has_live_worker(db)
                        if not has_live_kaggle:
                            kaggle_ok = KaggleOrchestrator.is_configured(db)
                            waiting_jobs = (
                                db.query(TTSJob)
                                .filter(TTSJob.status.in_(["queued", "starting_worker", "queued_kaggle"]))
                                .order_by(TTSJob.created_at.asc())
                                .all()
                            )
                            for wj in waiting_jobs:
                                age_s = (now_utc - wj.created_at).total_seconds() if wj.created_at else 999.0
                                if (not kaggle_ok) or (age_s >= cls.AUTO_FALLBACK_KAGGLE_QUEUED_SECONDS):
                                    wj.message = "Tự động chuyển sang Modal Serverless GPU do hàng đợi Kaggle quá tải..."
                                    db.commit()
                                    cls.spawn_worker_for_queue(
                                        db=db,
                                        user_id=wj.user_id,
                                        worker_id="modal_1",
                                    )
                                    break
            except Exception as err:
                print(f"[ModalOrchestrator] Queue loop notice: {err}")
            finally:
                try:
                    db.close()
                except Exception:
                    pass

            if cls._wake_event:
                cls._wake_event.wait(timeout=3.0)
                cls._wake_event.clear()
            else:
                time.sleep(3.0)
