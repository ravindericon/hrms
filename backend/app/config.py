from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://hrms:hrms_dev_pw@localhost:5432/hrms"
    jwt_secret: str = "dev-only-secret-change-me"
    jwt_ttl_minutes: int = 60 * 12
    # Comma separated Fernet keys; first one encrypts, all can decrypt (rotation).
    biometric_keys: str = ""
    cors_origins: str = "http://localhost:5173"
    bcrypt_rounds: int = 12
    run_scheduler: bool = True
    seed_demo: bool = True
    # where InsightFace models are downloaded/cached (buffalo_l is ~330 MB, fetched on first use)
    face_model_dir: str = "./.face_models"
    face_engine_preload: bool = True
    # employee document files (PAN, Aadhaar, certificates); keep out of git, back up with the database
    upload_dir: str = "./uploads"


settings = Settings()

# Render / Heroku hand out "postgres://" or "postgresql://" URLs; SQLAlchemy needs the psycopg 3 driver name.
for _prefix in ("postgres://", "postgresql://"):
    if settings.database_url.startswith(_prefix):
        settings.database_url = "postgresql+psycopg://" + settings.database_url[len(_prefix):]
