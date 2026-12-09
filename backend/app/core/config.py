"""애플리케이션 설정. 모든 값은 환경변수로 덮어쓸 수 있다."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://opendata:opendata@localhost:5432/opendata"
    storage_dir: Path = Path("./data/files")
    # 내려받은 원본·수정본을 파일로 보관할지. 기본은 보관하지 않음(PC 에 데이터 파일을 남기지 않음):
    # 원본은 볼 때 포털에서 다시 받아 메모리에서만 쓰고, 수정본은 서버가 켜져 있는 동안만 메모리에 둔다.
    # 파일을 보관해도 되는 서버에서는 STORE_FILES=true (이전 버전 보기·비교, 수정본 보관 가능)
    store_files: bool = False
    table_cache_mb: int = 200  # 메모리에 두는 표의 원본 크기 합 한도 (수정본은 한도와 별도로 유지)

    # 수집기
    http_timeout_seconds: float = 30.0
    http_request_interval_seconds: float = 0.5
    http_max_retries: int = 3
    http_user_agent: str = "Mozilla/5.0 (compatible; opendata-checker/0.1)"
    korail_base_url: str = "https://info.korail.com"
    datagokr_base_url: str = "https://www.data.go.kr"

    # 검토 대상 확장자. zip 은 그 안의 표(CSV·DBF)를 하나씩 검토한다 (app/parsing/archive.py)
    target_extensions: list[str] = ["csv", "zip"]

    # 스케줄러
    scheduler_enabled: bool = True
    schedule_cron: str = "0 3 * * *"  # 매일 03:00 (Asia/Seoul)
    misfire_grace_seconds: int = 12 * 3600  # 절전 등으로 예정 시각을 놓쳐도 이 시간 안에 깨어나면 실행
    catch_up_delay_seconds: int = 60  # 서버 시작 후 놓친 실행을 따라잡기 전 대기 (부팅 직후 네트워크 대기)

    # 검증 임계값
    type_inference_ratio: float = 0.95  # 비어있지 않은 값의 이 비율 이상이 같은 타입이면 컬럼 타입으로 확정
    # 필수 컬럼 판정 기준 (V001): 전체 행 수 구간별로 '이 비율 이상 채워진 컬럼'을 필수로 보고
    # 그 빈칸을 누락 의심으로 표시.
    # [최대 행 수, 최소 채움 비율] 오름차순, 마지막 구간은 최대 행 수 null(=그 이상 전부).
    # 행이 적으면 빈칸 몇 개도 눈에 띄는 문제이고, 행이 많으면 같은 비율이라도 빈칸이 수십~수백 개라
    # 원래 비워 두는 컬럼일 가능성이 커서 기준을 높인다. 환경변수 REQUIRED_FILL_TIERS='[[20,0.9],...]' 로 변경 가능
    required_fill_tiers: list[tuple[int | None, float]] = [
        (20, 0.90),  # ~20행: 빈칸 2개까지 (90%)
        (100, 0.95),  # ~100행: 빈칸 5개까지 (95%)
        (1_000, 0.98),  # ~1,000행: 빈칸 20개까지 (98%)
        (10_000, 0.995),  # ~10,000행: 빈칸 50개까지 (99.5%)
        (None, 0.999),  # 그 이상: 빈칸 0.1% 이하 (99.9%)
    ]

    def required_fill_ratio(self, row_count: int) -> float:
        """행 수에 해당하는 구간의 필수 판정 채움 비율."""
        for max_rows, ratio in self.required_fill_tiers:
            if max_rows is None or row_count <= max_rows:
                return ratio
        return self.required_fill_tiers[-1][1]
    outlier_iqr_k: float = 3.0
    outlier_min_samples: int = 30
    outlier_max_ratio: float = 0.01  # 이상치 비율이 이보다 크면 분포 자체가 넓은 것으로 보고 해당 컬럼은 건너뜀
    # 포털 컬럼 정의 규칙(C002~C004): 컬럼 값 중 이 비율 이상이 정의와 다르면 데이터가 아니라
    # 정의(또는 파일 전체의 표기 형식)가 틀린 것으로 보고, 셀마다 표시하지 않고 컬럼 단위 '정의 수정 필요' 1건으로 낸다
    spec_definition_ratio: float = 0.5
    # 최대길이(C003)·숫자 자릿수 표현방식(C004)은 정의보다 길 뿐 형식이 정상인 값이면 대개 정의가 좁은 것이라
    # 아래 중 하나만 맞아도 정의 문제로 본다: 위반이 이 비율 이상, 또는 같은 위반값이 이 횟수 이상 반복
    # (입력 실수는 드물고 한 번씩 나오지만, 반복되는 값은 원래 그런 값). 드물고 서로 다른 위반만 셀마다 표시
    spec_overflow_min_ratio: float = 0.05
    spec_overflow_repeat: int = 2
    # 위반이 이 건수 이상이면 비율이 낮아도 정의 문제 (입력 실수가 수백~수천 건일 리 없음.
    # 예: 역간최단거리 '구간거리내용' 최대 200자인데 서로 다른 긴 경로 2,860건, 1.3%)
    spec_overflow_min_count: int = 100
    category_max_distinct: int = 50
    max_issues_per_rule: int = 5000  # 규칙 하나가 너무 많은 이슈를 쏟아내는 것 방지


@lru_cache
def get_settings() -> Settings:
    return Settings()
