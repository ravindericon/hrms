import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import scheduler, seed
from app.config import settings
from app.db import SessionLocal
from app.models import Holiday
from app import face_engine
from app.routers import admin, attendance, audit_attendance, auth, compliance, dashboard, documents, feed, holidays, leave, me, onboarding, payroll, regularization, reports, shifts, staff, team

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _seed_extra_demo_data() -> None:
    from scripts import demo_holidays, seed_hr_demo
    try:
        demo_holidays.main()
        seed_hr_demo.main()
    except Exception:  # demo data is best effort; never take the API down
        logging.getLogger(__name__).exception("extra demo seed failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    first_boot = False
    with SessionLocal() as db:
        seed.seed_roles(db)
        if settings.seed_demo:
            seed.seed_demo(db)
            first_boot = db.query(Holiday).count() == 0
    if settings.seed_demo and first_boot:
        # fresh demo database (e.g. a new Render deploy): add holidays, shifts, attendance, payroll and feed once,
        # in the background so the health check is not held up
        asyncio.get_running_loop().run_in_executor(None, _seed_extra_demo_data)
    if settings.face_engine_preload:  # load the face model in the background so the first punch is fast
        asyncio.get_running_loop().run_in_executor(None, face_engine.warm_up)
    task = asyncio.create_task(scheduler.run_forever()) if settings.run_scheduler else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Empvanta HRMS API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")], allow_methods=["*"],
                   allow_headers=["*"], allow_credentials=False)
for r in (auth, onboarding, compliance, admin, staff, me, team, holidays, regularization, documents, payroll, feed, attendance, audit_attendance, shifts, leave, reports, dashboard):
    app.include_router(r.router)
app.include_router(leave.types_router)


@app.get("/health")
def health():
    return {"status": "ok"}
