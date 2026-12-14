import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import scheduler, seed
from app.config import settings
from app.db import SessionLocal
from app import face_engine
from app.routers import admin, attendance, audit_attendance, auth, dashboard, documents, feed, holidays, leave, me, payroll, regularization, reports, shifts, staff, team

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    with SessionLocal() as db:
        seed.seed_roles(db)
        if settings.seed_demo:
            seed.seed_demo(db)
    if settings.face_engine_preload:  # load the face model in the background so the first punch is fast
        asyncio.get_running_loop().run_in_executor(None, face_engine.warm_up)
    task = asyncio.create_task(scheduler.run_forever()) if settings.run_scheduler else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="HRMS API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")], allow_methods=["*"],
                   allow_headers=["*"], allow_credentials=False)
for r in (auth, admin, staff, me, team, holidays, regularization, documents, payroll, feed, attendance, audit_attendance, shifts, leave, reports, dashboard):
    app.include_router(r.router)
app.include_router(leave.types_router)


@app.get("/health")
def health():
    return {"status": "ok"}
