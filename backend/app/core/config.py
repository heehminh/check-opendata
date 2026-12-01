"""애플리케이션 설정. 모든 값은 환경변수로 덮어쓸 수 있다."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://opendata:opendata@localhost:5432/opendata"
    storage_dir: Path = Path("./data/files")

    # 수집기
    http_timeout_seconds: float = 30.0
    http_request_interval_seconds: float = 0.5
    http_max_retries: int = 3
    http_user_agent: str = "Mozilla/5.0 (compatible; opendata-checker/0.1)"
    korail_base_url: str = "https://info.korail.com"
    datagokr_base_url: str = "https://www.data.go.kr"

    # 검토 대상 확장자 (지금은 csv만)
    target_extensions: list[str] = ["csv"]

    # 스케줄러
    scheduler_enabled: bool = True
    schedule_cron: str = "0 3 * * *"  # 매일 03:00 (Asia/Seoul)

    # 검증 임계값
    type_inference_ratio: float = 0.95  # 비어있지 않은 값의 이 비율 이상이 같은 타입이면 컬럼 타입으로 확정
    required_fill_ratio: float = 0.9  # 이 비율 이상 채워진 컬럼의 빈 값은 '누락 의심'
    outlier_iqr_k: float = 3.0
    outlier_min_samples: int = 30
    outlier_max_ratio: float = 0.01  # 이상치 비율이 이보다 크면 분포 자체가 넓은 것으로 보고 해당 컬럼은 건너뜀
    category_max_distinct: int = 50
    max_issues_per_rule: int = 5000  # 규칙 하나가 너무 많은 이슈를 쏟아내는 것 방지


@lru_cache
def get_settings() -> Settings:
    return Settings()
