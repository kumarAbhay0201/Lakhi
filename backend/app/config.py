from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    backend_cors_origins: str = "http://localhost:3000"
    database_url: str = ""
    database_pool_max_size: int = 5
    database_connect_timeout_seconds: float = 10.0
    neon_auth_base_url: str = ""
    video_max_upload_size_bytes: int = 500 * 1024 * 1024
    video_max_duration_seconds: float = 180.0
    video_probe_timeout_seconds: float = 15.0
    video_upload_concurrency: int = 2
    ffprobe_path: str = "ffprobe"

    # Object storage (Neon Object Storage, S3 compatible). Server-side only.
    s3_endpoint_url: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_upload_url_ttl_seconds: int = 900
    s3_download_url_ttl_seconds: int = 300

    # Abuse and cost guards for the job pipeline.
    job_max_clips: int = 10
    job_max_clip_size_bytes: int = 500 * 1024 * 1024
    job_max_inspiration_size_bytes: int = 200 * 1024 * 1024
    job_max_total_size_bytes: int = 1536 * 1024 * 1024
    job_max_open_per_user: int = 2
    job_max_creates_per_hour: int = 10
    job_upload_window_seconds: int = 1800
    job_stale_heartbeat_seconds: int = 120
    job_max_attempts: int = 3
    output_width: int = 1080
    output_height: int = 1920
    output_fps: int = 30

    # Storage monitor (admin panel). Neon's S3 API cannot report plan capacity, so the
    # limit is configured here: set STORAGE_CAPACITY_BYTES to your plan's Object Storage allowance.
    storage_capacity_bytes: int = 10 * 1024**3  # R2 free tier
    storage_warn_ratio: float = 0.8
    storage_critical_ratio: float = 0.95
    storage_measure_cache_seconds: int = 300
    storage_list_max_objects: int = 20000

    # Welcome email (ZeptoMail by Zoho). Leave the token empty to switch sending off.
    zeptomail_api_token: str = ""
    zeptomail_api_host: str = "api.zeptomail.in"
    mail_from_address: str = ""
    mail_from_name: str = "Sublimer"
    site_url: str = "https://www.sublimer.app"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.backend_cors_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
