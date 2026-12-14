import os
import time
import asyncio
import signal
import glob
import shutil
import sqlite3
import ssl
import socket



from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.config import settings
from app.database import engine, Base
from app.services.audio_service import AudioService
from app.services.mock_worker import MockWorker

# Import all routers
from app.routers import health, voice_samples, voice_design, tts, jobs, internal_worker, auth, admin, audio, compat, asr, video_dubbing
from app.routers import settings as settings_router

# Auto-shutdown state
last_request_time = time.time()

async def auto_shutdown_monitor():
    global last_request_time
    print("[AutoShutdown] Idle monitor started. Server will shut down if inactive for 5 minutes (300s).")
    while True:
        await asyncio.sleep(10)
        elapsed = time.time() - last_request_time
        if elapsed > 300:  # 5 minutes
            # Double check if there are any active jobs in the database
            from app.database import SessionLocal
            from app.models import TTSJob, VideoDubbingJob
            db = SessionLocal()
            try:
                active_job = db.query(TTSJob).filter(
                    TTSJob.status.in_([
                        "queued",
                        "starting_worker",
                        "booting_kaggle",
                        "queued_kaggle",
                        "running",
                        "preparing_input",
                        "loading_model",
                        "generating_audio",
                        "separating_audio",
                        "transcribing",
                        "generating_tts",
                        "mixing_audio",
                        "exporting_wav",
                    ])
                ).first()
                active_dub = db.query(VideoDubbingJob).filter(
                    VideoDubbingJob.status.in_([
                        "downloading",
                        "separating_audio",
                        "transcribing",
                        "translating",
                        "generating_tts",
                        "mixing_audio",
                        "muxing_video",
                    ])
                ).first()
                if active_job or active_dub:
                    # Reset timer if there is an active job, so we don't shut down while working!
                    last_request_time = time.time()
                    running_id = active_job.id if active_job else active_dub.id
                    print(f"[AutoShutdown] Active job {running_id} is running. Delaying shutdown.")
                    continue
            except Exception as e:
                print(f"[AutoShutdown] Error checking active jobs: {e}")
            finally:
                db.close()
                
            print(f"[AutoShutdown] Server has been idle for {int(elapsed)} seconds. Shutting down process...")
            os.kill(os.getpid(), signal.SIGTERM)
            break

def run_startup_data_recovery():
    """Runs database salvage and alignment routines after table creation."""
    from app.database import salvage_corrupted_databases, auto_align_legacy_user_ids, verify_and_heal_database
    try:
        salvage_corrupted_databases(settings.DATABASE_URL)
        auto_align_legacy_user_ids(settings.DATABASE_URL)
        verify_and_heal_database(settings.DATABASE_URL, force_rebuild=False)
        engine.dispose()
    except Exception as ex:
        print(f"[Startup Recovery Error] {ex}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Reset last request time on startup to avoid immediate shutdown after slow container starts
    global last_request_time
    last_request_time = time.time()

    # Startup actions (triggered rebuild)
    print("[Main] Initializing OmniVoice On-Demand Gateway...")
    AudioService.ensure_directories()
    
    # Explicitly import models to register with Base.metadata
    import app.models
    
    # Initialize DB tables
    print("[Main] Initializing SQLite database tables...")
    Base.metadata.create_all(bind=engine)
    
    # Run SQLite migration for any added columns
    from app.database import migrate_database
    migrate_database(settings.DATABASE_URL)
    
    # Run automatic database recovery and ownership alignment
    run_startup_data_recovery()
    
    # Seed default admin account phucsd@gmail.com
    print("[Main] Seeding default admin account (phucsd@gmail.com) if not present...")
    from app.database import SessionLocal
    from app.models import User
    from app.utils.auth import get_password_hash, verify_password
    from sqlalchemy import text
    import secrets
    db = SessionLocal()
    try:
        # Migrate legacy admin if exists safely without UNIQUE constraint error
        legacy_admin = db.query(User).filter((User.username == "admin") | (User.email == "admin@omnivoice.local")).first()
        existing_phucsd = db.query(User).filter((User.email == "phucsd@gmail.com") | (User.username == "phucsd@gmail.com")).first()
        
        if legacy_admin:
            if existing_phucsd and existing_phucsd.id != legacy_admin.id:
                try:
                    db.execute(text("UPDATE voice_samples SET user_id = :new_id WHERE user_id = :old_id"), {"new_id": existing_phucsd.id, "old_id": legacy_admin.id})
                    db.execute(text("UPDATE api_keys SET user_id = :new_id WHERE user_id = :old_id"), {"new_id": existing_phucsd.id, "old_id": legacy_admin.id})
                    db.execute(text("UPDATE tts_jobs SET user_id = :new_id WHERE user_id = :old_id"), {"new_id": existing_phucsd.id, "old_id": legacy_admin.id})
                    db.execute(text("UPDATE video_dubbing_jobs SET user_id = :new_id WHERE user_id = :old_id"), {"new_id": existing_phucsd.id, "old_id": legacy_admin.id})
                    db.execute(text("UPDATE voice_design_previews SET user_id = :new_id WHERE user_id = :old_id"), {"new_id": existing_phucsd.id, "old_id": legacy_admin.id})
                    db.delete(legacy_admin)
                    existing_phucsd.is_admin = True
                    existing_phucsd.is_approved = True
                    existing_phucsd.is_verified = True
                    db.commit()
                    print("[Admin Transfer] Merged legacy admin into existing phucsd@gmail.com account")
                except Exception as merge_err:
                    db.rollback()
                    print(f"[Admin Transfer Error] Merge failed: {merge_err}")
            else:
                legacy_admin.username = "phucsd@gmail.com"
                legacy_admin.email = "phucsd@gmail.com"
                legacy_admin.is_admin = True
                legacy_admin.is_approved = True
                legacy_admin.is_verified = True
                db.commit()
                print("[Admin Transfer] Transferred legacy admin account to phucsd@gmail.com")

        admin_user = db.query(User).filter((User.email == "phucsd@gmail.com") | (User.username == "phucsd@gmail.com")).first()
        if not admin_user:
            from app.utils.ids import generate_id
            env_admin_pass = os.environ.get("ADMIN_PASSWORD", "").strip()
            if env_admin_pass:
                admin_pass = env_admin_pass
            elif settings.APP_ENV == "testing":
                admin_pass = "admin_password_2026"
            else:
                admin_pass = secrets.token_urlsafe(18)
                print("[Bootstrap] Initial admin user created without ADMIN_PASSWORD env; generated random credentials cleanly (set ADMIN_PASSWORD secret or reset via DB/OAuth).")
            hashed_pwd = get_password_hash(admin_pass)
            api_key = f"ovg_live_{secrets.token_hex(24)}"
            admin_user = User(
                id=generate_id("usr"),
                username="phucsd@gmail.com",
                email="phucsd@gmail.com",
                hashed_password=hashed_pwd,
                is_verified=True,
                is_admin=True,
                is_approved=True,
                api_key=api_key
            )
            db.add(admin_user)
            db.commit()
        else:
            changed = False
            if not admin_user.is_verified or not admin_user.is_approved or not admin_user.is_admin:
                admin_user.is_verified = True
                admin_user.is_approved = True
                admin_user.is_admin = True
                changed = True
            if settings.APP_ENV != "testing" and admin_user.hashed_password and verify_password("admin_password_2026", admin_user.hashed_password):
                env_admin_pass = os.environ.get("ADMIN_PASSWORD", "").strip()
                new_admin_pass = env_admin_pass or secrets.token_urlsafe(18)
                admin_user.hashed_password = get_password_hash(new_admin_pass)
                changed = True
                print("[Security] Replaced legacy default admin password on startup.")
            if changed:
                db.commit()
        # Seed default LLM Profile if none exist
        from app.models import LLMProfile, SystemSetting
        if db.query(LLMProfile).count() == 0:
            def get_setting_val(k, default):
                s = db.query(SystemSetting).filter(SystemSetting.key == k).first()
                return s.value if s else default
            
            p_provider = get_setting_val("llm_provider", settings.LLM_PROVIDER)
            p_key = get_setting_val("llm_api_key", settings.LLM_API_KEY)
            p_model = get_setting_val("llm_model", settings.LLM_MODEL)
            p_ep = get_setting_val("llm_custom_endpoint", settings.LLM_CUSTOM_ENDPOINT)
            p_eff = get_setting_val("llm_thinking_effort", settings.LLM_THINKING_EFFORT)
            
            default_profile = LLMProfile(
                id="llm_default_gemini",
                name="Default Gemini Flash Profile",
                provider=p_provider or "gemini",
                api_key=p_key or "",
                model=p_model or "gemini-2.5-flash",
                custom_endpoint=p_ep or "",
                thinking_effort=p_eff or "none",
                is_active=True
            )
            db.add(default_profile)
            db.commit()
            print("[Main] Default LLM Profile seeded and activated.")

        if settings.APP_ENV != "testing":
            from app.services.kaggle_orchestrator import KaggleOrchestrator
            from app.services.modal_orchestrator import ModalOrchestrator
            KaggleOrchestrator.sync_env_credentials_and_dedup(db)
            ModalOrchestrator.sync_env_credentials(db)
    except Exception as e:
        print(f"[Main ERROR] Failed to seed default admin or LLM profile: {e}")
    finally:
        db.close()
        
    # Resolve effective worker mode from SystemSetting override (unless in testing mode)
    effective_worker_mode = settings.WORKER_MODE
    if settings.APP_ENV != "testing":
        db_wm = SessionLocal()
        try:
            from app.models import SystemSetting as _SysSetting
            wm_row = db_wm.query(_SysSetting).filter(_SysSetting.key == "worker_mode").first()
            if wm_row and wm_row.value.strip() in ("mock", "kaggle", "modal", "auto"):
                effective_worker_mode = wm_row.value.strip()
                settings.WORKER_MODE = effective_worker_mode
        except Exception:
            pass
        finally:
            db_wm.close()

    # Start background worker orchestrator(s) based on effective_worker_mode
    if effective_worker_mode == "mock":
        print("[Main] Running in MOCK worker mode. Initializing MockWorker background thread...")
        MockWorker.start()
    elif effective_worker_mode == "modal":
        print("[Main] Running in MODAL Serverless GPU worker mode. Initializing ModalOrchestrator...")
        from app.services.modal_orchestrator import ModalOrchestrator
        ModalOrchestrator.start_queue_runner()
    elif effective_worker_mode == "auto":
        print("[Main] Running in AUTO Hybrid (Kaggle + Modal Fallback) worker mode...")
        from app.services.kaggle_orchestrator import KaggleOrchestrator
        from app.services.modal_orchestrator import ModalOrchestrator
        KaggleOrchestrator.start_queue_runner()
        ModalOrchestrator.start_queue_runner()
    else:
        print("[Main] Running in KAGGLE worker mode. Initializing KaggleOrchestrator queue runner...")
        from app.services.kaggle_orchestrator import KaggleOrchestrator
        KaggleOrchestrator.start_queue_runner()
        
    # Start auto-shutdown idle monitor (disabled by default, enabled only if ENABLE_AUTO_SHUTDOWN=true)
    # This prevents the server from shutting down unexpectedly during local development or VM hosting.
    shutdown_task = None
    if os.environ.get("ENABLE_AUTO_SHUTDOWN") == "true":
        shutdown_task = asyncio.create_task(auto_shutdown_monitor())
        print("[Main] Auto-shutdown monitor started.")
    else:
        print("[Main] Auto-shutdown monitor disabled.")
        
    yield
    
    # Shutdown actions
    print("[Main] Shutting down background tasks...")
    if shutdown_task:
        shutdown_task.cancel()
        try:
            await shutdown_task
        except asyncio.CancelledError:
            pass

    MockWorker.stop()
    from app.services.kaggle_orchestrator import KaggleOrchestrator
    from app.services.modal_orchestrator import ModalOrchestrator
    KaggleOrchestrator.stop_queue_runner()
    ModalOrchestrator.stop_queue_runner()
    print("[Main] Gateway shutdown complete.")


app = FastAPI(
    title="OmniVoice On-Demand Gateway",
    description="Gateway managing job queues, audio storage, and polling orchestrations for OmniVoice GPU Workers.",
    version="1.0.0",
    lifespan=lifespan
)

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Allow Hugging Face Space wrapper iframe while blocking arbitrary third-party clickjacking
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'self' https://huggingface.co https://*.hf.space"
    )
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=(), payment=()"

    content_type = response.headers.get("content-type", "")
    if content_type.startswith("text/html") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    elif request.url.path.startswith("/assets/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"

    return response

@app.middleware("http")
async def log_api_usage(request: Request, call_next):
    path = request.url.path
    
    # Exclude high-frequency polling, media streams, and worker endpoints from DB logging
    is_polling = (
        path.startswith("/v1/internal/")
        or path.startswith("/v1/auth/me")
        or (request.method == "GET" and (
            (path.startswith("/v1/tts/jobs/") and len(path) > 13)
            or (path.startswith("/v1/voice-design/previews/") and len(path) > 26)
            or (path.startswith("/v1/jobs/") and len(path) > 9)
            or path.startswith("/v1/video-dubbing/jobs")
            or path.endswith(("/audio", "/video", "/output", "/vocals", "/bgm", "/dubbed-audio", "/previews"))
        ))
        or (request.method == "POST" and path == "/v1/jobs/batch")
    )
    
    is_loggable = (
        request.method != "OPTIONS"
        and not is_polling
        and not path.startswith("/health")
        and not path.startswith("/docs")
        and not path.startswith("/redoc")
        and not path.endswith("openapi.json")
        and not path.endswith("favicon.ico")
    )
    
    if not is_loggable:
        return await call_next(request)
        
    start_time = time.time()
    response = await call_next(request)
    duration_ms = (time.time() - start_time) * 1000
    
    # Try resolving user from X-API-Key, X-OV-API-Key or Authorization header token
    user_id = None
    token = None
    x_key = request.headers.get("x-api-key") or request.headers.get("x-ov-api-key")
    if x_key:
        token = x_key.split(" ", 1)[1] if x_key.startswith("Bearer ") else x_key
    else:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            
    if token:
        from app.database import SessionLocal
        from app.models import User, ApiKey
        from jose import jwt
        db = SessionLocal()
        try:
            # 1. Try new ApiKey table
            api_key_obj = db.query(ApiKey).filter(ApiKey.key == token).first()
            if api_key_obj:
                user_id = api_key_obj.user_id
            else:
                # Fallback to old User.api_key
                user = db.query(User).filter(User.api_key == token).first()
                if user:
                    user_id = user.id
                else:
                    # 2. Try JWT
                    try:
                        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
                        username = payload.get("sub")
                        if username:
                            user = db.query(User).filter(User.username == username).first()
                            if user:
                                user_id = user.id
                    except Exception:
                        pass
        except Exception as e:
            print(f"[Middleware API Logger] Database error: {e}")
        finally:
            db.close()
            
    # Save log entry
    from app.database import SessionLocal
    from app.models import ApiUsageLog
    from app.utils.ids import generate_id
    db = SessionLocal()
    try:
        log_entry = ApiUsageLog(
            id=generate_id("log"),
            user_id=user_id,
            endpoint=path,
            method=request.method,
            status_code=response.status_code,
            ip_address=request.client.host if request.client else None,
            duration_ms=duration_ms
        )
        db.add(log_entry)
        db.commit()
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        print(f"[Middleware API Logger] Failed to save log: {e}")
    finally:
        db.close()
        
    return response

@app.middleware("http")
async def update_last_request_time(request: Request, call_next):
    global last_request_time
    path = request.url.path
    # Ignore OPTIONS requests, health checks, documentation pages, and icons
    if (
        request.method != "OPTIONS"
        and not path.startswith("/health")
        and not path.startswith("/docs")
        and not path.startswith("/redoc")
        and not path.endswith("openapi.json")
        and not path.endswith("favicon.ico")
    ):
        last_request_time = time.time()
        print(f"[AutoShutdown] Request to {path} updated last activity time.")
    return await call_next(request)

# CORS setup (registered AFTER @app.middleware("http") so CORSMiddleware is the outermost layer)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"https://([a-z0-9-]+\.)?omnivoice-gateway\.pages\.dev",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-OV-API-Key",
        "xi-api-key",
        "Accept",
        "Range",
        "If-Range",
        "Cache-Control",
    ],
    expose_headers=[
        "Content-Range",
        "Accept-Ranges",
        "Content-Length",
        "Content-Disposition",
    ],
)

@app.get("/v1/openapi.json", include_in_schema=False)
def get_v1_openapi():
    return app.openapi()

# Register routers
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(voice_samples.router)
from app.routers.voice_samples import public_library_router
app.include_router(public_library_router)
app.include_router(voice_design.router)
app.include_router(tts.router)
app.include_router(asr.router)
app.include_router(video_dubbing.router)
app.include_router(jobs.router)
app.include_router(internal_worker.router)
app.include_router(settings_router.router)
app.include_router(audio.router)
app.include_router(compat.router)

# Mount ElevenLabs compatibility router
from app.routers.compat import elevenlabs_compat_router
app.include_router(elevenlabs_compat_router)

# Serve built frontend static bundle if present (after all API routers are registered)
from fastapi.staticfiles import StaticFiles

frontend_dist_candidates = [
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../frontend/dist")),
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../frontend/dist")),
    os.path.abspath("../frontend/dist"),
]
frontend_dist = next((p for p in frontend_dist_candidates if os.path.exists(p) and os.path.exists(os.path.join(p, "index.html"))), None)

if frontend_dist:
    print(f"[Main] Mounting frontend static bundle from {frontend_dist}")
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
else:
    @app.get("/")
    def read_root():
        return {
            "status": "online",
            "app": "OmniVoice On-Demand Gateway",
            "version": "1.0.0",
            "docs_url": "/docs"
        }

