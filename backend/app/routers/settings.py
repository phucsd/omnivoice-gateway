from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from app.database import get_db
from app.models import User, UserSetting, SystemSetting
from app.config import settings
from app.utils.auth import get_current_user, get_user_or_api_key

router = APIRouter(prefix="/v1/settings", tags=["Settings"])

class SettingsResponse(BaseModel):
  kaggle_username: str
  kaggle_key_configured: bool
  kaggle_kernel_ref: str
  kaggle_kernel_slug: str
  kaggle_kernel_title: str
  kaggle_accelerator: str
  kaggle_timeout_seconds: int
  kaggle_worker_dir: str
  worker_mode: str
  ui_layout: str
  modal_token_id: str = ""
  modal_token_secret_configured: bool = False
  modal_app_name: str = "omnivoice-modal-worker"
  modal_gpu: str = "L4"

class SettingsUpdateRequest(BaseModel):
  kaggle_username: Optional[str] = None
  kaggle_key: Optional[str] = None
  kaggle_kernel_ref: Optional[str] = None
  kaggle_kernel_slug: Optional[str] = None
  kaggle_kernel_title: Optional[str] = None
  kaggle_accelerator: Optional[str] = None
  kaggle_timeout_seconds: Optional[int] = None
  kaggle_worker_dir: Optional[str] = None
  worker_mode: Optional[str] = None
  modal_token_id: Optional[str] = None
  modal_token_secret: Optional[str] = None
  modal_app_name: Optional[str] = None
  modal_gpu: Optional[str] = None

@router.get("", response_model=SettingsResponse)
def get_system_settings(db: Session = Depends(get_db), current_user: User = Depends(get_user_or_api_key)):
    """Retrieves current user's settings, masking the Kaggle key for security."""
    # Load defaults
    username = settings.KAGGLE_USERNAME
    key_configured = bool(settings.KAGGLE_KEY)
    kernel_ref = settings.KAGGLE_KERNEL_REF
    kernel_slug = settings.KAGGLE_KERNEL_SLUG
    kernel_title = settings.KAGGLE_KERNEL_TITLE
    accelerator = settings.KAGGLE_ACCELERATOR
    timeout_seconds = settings.KAGGLE_TIMEOUT_SECONDS
    worker_dir = settings.KAGGLE_WORKER_DIR

    # Load SystemSetting global overrides, then UserSetting per-user overrides
    def get_setting(key: str, default_val):
        val = default_val
        sys_entry = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if sys_entry and sys_entry.value.strip():
            val = sys_entry.value.strip()
        entry = db.query(UserSetting).filter(UserSetting.user_id == current_user.id, UserSetting.key == key).first()
        if entry and entry.value.strip():
            val = entry.value.strip()
        return val

    username = get_setting("kaggle_username", username)
    db_key = get_setting("kaggle_key", "")
    if db_key:
        key_configured = True
    kernel_ref = get_setting("kaggle_kernel_ref", kernel_ref)
    kernel_slug = get_setting("kaggle_kernel_slug", kernel_slug)
    kernel_title = get_setting("kaggle_kernel_title", kernel_title)
    accelerator = get_setting("kaggle_accelerator", accelerator)
    
    timeout_str = get_setting("kaggle_timeout_seconds", str(timeout_seconds))
    try:
        timeout_seconds = int(timeout_str)
    except ValueError:
        pass
        
    worker_dir = get_setting("kaggle_worker_dir", worker_dir)
    
    ui_layout_entry = db.query(SystemSetting).filter(SystemSetting.key == "ui_layout").first()
    ui_layout = ui_layout_entry.value.strip() if ui_layout_entry and ui_layout_entry.value.strip() else "modern"

    wm_entry = db.query(SystemSetting).filter(SystemSetting.key == "worker_mode").first()
    effective_worker_mode = (
        wm_entry.value.strip()
        if (wm_entry and wm_entry.value.strip() in ("mock", "kaggle", "modal", "auto"))
        else settings.WORKER_MODE
    )

    from app.services.modal_orchestrator import ModalOrchestrator
    m_tid, m_tsec, m_app, m_gpu = ModalOrchestrator.get_credentials(db, current_user.id)

    return SettingsResponse(
        kaggle_username=username,
        kaggle_key_configured=key_configured,
        kaggle_kernel_ref=kernel_ref,
        kaggle_kernel_slug=kernel_slug,
        kaggle_kernel_title=kernel_title,
        kaggle_accelerator=accelerator,
        kaggle_timeout_seconds=timeout_seconds,
        kaggle_worker_dir=worker_dir,
        worker_mode=effective_worker_mode,
        ui_layout=ui_layout,
        modal_token_id=m_tid,
        modal_token_secret_configured=bool(m_tsec),
        modal_app_name=m_app,
        modal_gpu=m_gpu,
    )

@router.post("", response_model=dict)
def update_system_settings(payload: SettingsUpdateRequest, db: Session = Depends(get_db), current_user: User = Depends(get_user_or_api_key)):
    """Saves updated Kaggle & Modal settings in the database for the user (and SystemSetting if admin)."""
    from app.utils.ids import generate_id
    def save_setting(key: str, val: Optional[str]):
        if val is None:
            return
        entries = db.query(UserSetting).filter(UserSetting.user_id == current_user.id, UserSetting.key == key).all()
        if not entries:
            entry = UserSetting(id=generate_id("us"), user_id=current_user.id, key=key, value=str(val))
            db.add(entry)
        else:
            entries[0].value = str(val)
            for extra in entries[1:]:
                db.delete(extra)

    def save_sys_setting(key: str, val: Optional[str]):
        if val is None:
            return
        s_row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not s_row:
            db.add(SystemSetting(key=key, value=str(val)))
        else:
            s_row.value = str(val)

    try:
        if payload.worker_mode is not None:
            if payload.worker_mode not in ("mock", "kaggle", "modal", "auto"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="worker_mode phải thuộc ('mock', 'kaggle', 'modal', 'auto').",
                )
            if not current_user.is_admin:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Chỉ Quản trị viên mới được phép thay đổi chế độ Worker toàn hệ thống.",
                )

        save_setting("kaggle_username", payload.kaggle_username)
        save_setting("kaggle_key", payload.kaggle_key)
        save_setting("kaggle_kernel_ref", payload.kaggle_kernel_ref)
        save_setting("kaggle_kernel_slug", payload.kaggle_kernel_slug)
        save_setting("kaggle_kernel_title", payload.kaggle_kernel_title)
        save_setting("kaggle_accelerator", payload.kaggle_accelerator)
        save_setting("kaggle_timeout_seconds", payload.kaggle_timeout_seconds)

        save_setting("modal_token_id", payload.modal_token_id)
        save_setting("modal_token_secret", payload.modal_token_secret)
        save_setting("modal_app_name", payload.modal_app_name)
        save_setting("modal_gpu", payload.modal_gpu)

        if current_user.is_admin:
            save_setting("kaggle_worker_dir", payload.kaggle_worker_dir)
            save_sys_setting("modal_token_id", payload.modal_token_id)
            save_sys_setting("modal_token_secret", payload.modal_token_secret)
            save_sys_setting("modal_app_name", payload.modal_app_name)
            save_sys_setting("modal_gpu", payload.modal_gpu)
            if payload.worker_mode is not None:
                save_sys_setting("worker_mode", payload.worker_mode)
                if settings.APP_ENV != "testing":
                    settings.WORKER_MODE = payload.worker_mode
                    from app.services.mock_worker import MockWorker
                    from app.services.kaggle_orchestrator import KaggleOrchestrator
                    from app.services.modal_orchestrator import ModalOrchestrator
                    if payload.worker_mode == "mock":
                        KaggleOrchestrator.stop_queue_runner()
                        ModalOrchestrator.stop_queue_runner()
                        MockWorker.start()
                    elif payload.worker_mode == "modal":
                        MockWorker.stop()
                        KaggleOrchestrator.stop_queue_runner()
                        ModalOrchestrator.start_queue_runner()
                    elif payload.worker_mode == "auto":
                        MockWorker.stop()
                        KaggleOrchestrator.start_queue_runner()
                        ModalOrchestrator.start_queue_runner()
                    else:
                        MockWorker.stop()
                        ModalOrchestrator.stop_queue_runner()
                        KaggleOrchestrator.start_queue_runner()

        db.commit()
        return {"status": "success", "message": "Cập nhật cấu hình thành công."}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi ghi cấu hình: {e}"
        )

@router.post("/test-kaggle", response_model=dict)
def test_kaggle_connection(db: Session = Depends(get_db), current_user: User = Depends(get_user_or_api_key)):
    """Tests the connection to Kaggle API using the saved credentials for the user."""
    import sys
    import subprocess
    from app.services.kaggle_orchestrator import KaggleOrchestrator
    
    username, key, _, _ = KaggleOrchestrator.get_credentials(db, current_user.id)
    
    if not username or not key:
        return {
            "success": False,
            "message": "Cấu hình Kaggle Username hoặc API Key đang để trống."
        }
        
    env = KaggleOrchestrator.build_kaggle_env(username, key)
    
    # Run using sys.executable -c entrypoint to prevent Windows PATH lookup errors and module errors
    cmd = [sys.executable, "-c", "from kaggle.cli import main; main()", "kernels", "list", "--mine", "--page-size", "1"]
    
    try:
        res = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            shell=False
        )
        stdout, stderr = res.communicate()
        
        if res.returncode == 0:
            return {
                "success": True,
                "message": "Kết nối thành công tới Kaggle API!"
            }
        else:
            err_msg = stderr.strip() or stdout.strip() or "Kaggle CLI returned non-zero code."
            return {
                "success": False,
                "message": f"Kết nối thất bại: {err_msg}"
            }
    except Exception as e:
        return {
            "success": False,
            "message": f"Lỗi hệ thống khi gọi Kaggle CLI: {e}"
        }

@router.post("/push-notebook", response_model=dict)
def push_notebook_to_kaggle(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Prepares and pushes the worker notebook to Kaggle for the user, returning the notebook web URL."""
    from app.services.kaggle_orchestrator import KaggleOrchestrator
    from app.services.kaggle_notebook_builder import KaggleNotebookBuilder
    from app.services.worker_session_service import WorkerSessionService
    import os
    import sys
    import subprocess
    
    if not KaggleOrchestrator.is_configured(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kaggle chưa được cấu hình. Vui lòng cập nhật cài đặt trước."
        )
        
    try:
        # Prepare files in the actual active worker-1 directory (omnivoice-worker-1, dataset_sources=[])
        worker_dir = KaggleNotebookBuilder.prepare_all(
            job={"worker_id": "worker_1", "user_id": current_user.id},
            db=db,
            is_daemon=True,
            user_id=current_user.id,
        )
        username, key, _, _ = KaggleOrchestrator.get_credentials(db, current_user.id)
        target_slug = "omnivoice-worker-1"
        kernel_ref = f"{username}/{target_slug}"
        
        # Resolve accelerator and timeout settings
        accelerator = settings.KAGGLE_ACCELERATOR
        timeout = settings.KAGGLE_TIMEOUT_SECONDS
        
        db_acc = db.query(UserSetting).filter(UserSetting.user_id == current_user.id, UserSetting.key == "kaggle_accelerator").first()
        db_timeout = db.query(UserSetting).filter(UserSetting.user_id == current_user.id, UserSetting.key == "kaggle_timeout_seconds").first()
        if db_acc and db_acc.value.strip():
            accelerator = db_acc.value.strip()
        if db_timeout and db_timeout.value.strip():
            try:
                timeout = int(db_timeout.value.strip())
            except ValueError:
                pass
                
        # Prepare the environment with credentials
        env = KaggleOrchestrator.build_kaggle_env(username, key)

        # Map accelerator
        mapped_acc = "NvidiaTeslaT4"
        if accelerator:
            acc_lower = accelerator.lower()
            if "p100" in acc_lower:
                mapped_acc = "NvidiaTeslaP100"
            elif "t4" in acc_lower:
                mapped_acc = "NvidiaTeslaT4"
            else:
                mapped_acc = accelerator

        # If omnivoice-worker-1 already has a wedged QUEUED run with 0 live Gateway workers, clear it first so versions never stack in QUEUED
        prior_status = KaggleOrchestrator._query_slot_kaggle_status(username, key, target_slug)
        if "queued" in prior_status and not KaggleOrchestrator.has_live_worker(db):
            KaggleOrchestrator._purge_wedged_worker_kernels(user_id=current_user.id, slugs=(target_slug,))

        cmd = [sys.executable, "-c", "from kaggle.cli import main; main()", "kernels", "push", "-p", os.path.abspath(worker_dir), "--timeout", str(timeout), "--accelerator", mapped_acc]
        
        res = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            shell=False
        )
        stdout, stderr = res.communicate()
        stdout_clean = (stdout or "").strip()
        stderr_clean = (stderr or "").strip()
        stdout_lower = stdout_clean.lower()
        has_cli_push_error = (
            "kernel push error" in stdout_lower
            or stdout_lower.startswith("error:")
            or "maximum batch gpu session count" in stdout_lower
            or "403 - forbidden" in stdout_lower
            or "401 - unauthorized" in stdout_lower
        )
        
        if res.returncode == 0 and not has_cli_push_error:
            WorkerSessionService.register_worker(db, "worker_1", "booting", "Pushed manually via Kaggle Settings...")
            notebook_url = f"https://www.kaggle.com/code/{kernel_ref}"
            return {
                "success": True,
                "message": "Đã đẩy worker notebook lên Kaggle thành công!",
                "url": notebook_url
            }
        else:
            err_msg = stderr_clean or stdout_clean or "Kaggle CLI returned non-zero code."
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Lỗi đẩy notebook: {err_msg}"
            )
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi hệ thống khi đẩy notebook: {e}"
        )

@router.post("/push-dubbing-notebook", response_model=dict)
def push_dubbing_notebook_to_kaggle(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Prepares and pushes the dedicated DUBBING worker notebook to Kaggle."""
    from app.services.kaggle_orchestrator import KaggleOrchestrator
    from app.services.dubbing_notebook_builder import DubbingNotebookBuilder
    import os
    import sys
    import subprocess

    if not KaggleOrchestrator.is_configured(db, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kaggle chưa được cấu hình. Vui lòng cập nhật cài đặt trước."
        )

    try:
        worker_dir = DubbingNotebookBuilder.prepare_all(db=db, user_id=current_user.id)
        username, key, _, _ = KaggleOrchestrator.get_credentials(db, current_user.id)
        env = KaggleOrchestrator.build_kaggle_env(username, key)

        dubbing_slug = f"{username}/omnivoice-dubbing-worker"
        cmd = [sys.executable, "-c", "from kaggle.cli import main; main()", "kernels", "push", "-p", os.path.abspath(worker_dir), "--timeout", "3600", "--accelerator", "NvidiaTeslaT4"]

        res = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            shell=False
        )
        stdout, stderr = res.communicate()
        stdout_clean = (stdout or "").strip()
        stderr_clean = (stderr or "").strip()
        stdout_lower = stdout_clean.lower()
        has_cli_push_error = (
            "kernel push error" in stdout_lower
            or stdout_lower.startswith("error:")
            or "maximum batch gpu session count" in stdout_lower
        )

        if res.returncode == 0 and not has_cli_push_error:
            return {
                "success": True,
                "message": "Đã đẩy Notebook Dubbing chuyên biệt lên Kaggle thành công!",
                "url": f"https://www.kaggle.com/code/{dubbing_slug}"
            }
        else:
            err_msg = stderr_clean or stdout_clean or "Kaggle CLI error"
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Lỗi đẩy Notebook Dubbing: {err_msg}"
            )
    except Exception as e:
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi hệ thống khi đẩy Notebook Dubbing: {e}"
        )


@router.post("/reset-workers", response_model=dict)
def reset_kaggle_workers(
    last_worker_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_user_or_api_key),
):
    """
    Terminates disposable Kaggle GPU worker kernels (omnivoice-worker-1 / omnivoice-worker-2)
    and immediately marks Gateway WorkerSession rows as stopped so subsequent jobs perform a clean cold-start.
    """
    from datetime import datetime, timedelta
    from app.models import WorkerSession
    from app.services.kaggle_orchestrator import KaggleOrchestrator

    KaggleOrchestrator._purge_wedged_worker_kernels(
        user_id=current_user.id,
        slugs=("omnivoice-worker-1", "omnivoice-worker-2"),
    )
    KaggleOrchestrator._push_cooldown_until = 0.0

    now_utc = datetime.utcnow()
    older_utc = now_utc - timedelta(minutes=10)
    sessions = db.query(WorkerSession).all()
    for sess in sessions:
        sess.status = "stopped"
        sess.current_job_id = None
        sess.message = "Reset via /v1/settings/reset-workers"
        if last_worker_id and sess.worker_id == last_worker_id:
            sess.stopped_at = now_utc
            sess.last_heartbeat_at = older_utc
        else:
            sess.stopped_at = older_utc
            sess.last_heartbeat_at = older_utc
    db.commit()

    return {
        "success": True,
        "message": "Đã hủy các phiên GPU Worker Kaggle đang chạy và làm sạch trạng thái WorkerSession.",
    }


@router.post("/test-modal", response_model=dict)
def test_modal_connection(db: Session = Depends(get_db), current_user: User = Depends(get_user_or_api_key)):
    """Tests Modal API token authentication and checks whether the OmniVoice GPU Snapshot worker is deployed."""
    from app.services.modal_orchestrator import ModalOrchestrator

    return ModalOrchestrator.test_connection(db, current_user.id)


@router.post("/deploy-modal", response_model=dict)
def deploy_modal_worker(db: Session = Depends(get_db), current_user: User = Depends(get_user_or_api_key)):
    """Deploys the GPU-Snapshotted OmniVoice Worker App to the configured Modal workspace."""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ Quản trị viên mới có quyền triển khai Modal GPU Worker.",
        )
    from app.services.modal_orchestrator import ModalOrchestrator

    result = ModalOrchestrator.deploy_worker(db, current_user.id)
    if not result.get("success"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("message") or "Triển khai Modal Worker thất bại.",
        )
    return result



