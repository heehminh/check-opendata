"""ORM 모델.

- Dataset: 포털에 공개된 데이터셋 1건 (목록 메타 + 검토 상태)
- DatasetVersion: 데이터셋의 표 1개 버전. 포털 원본(original) 또는 사용자가 고친 수정본(revision).
  포털 파일이 ZIP 이면 그 안의 표마다 원본 버전이 하나씩 생긴다 (member_path)
- ValidationRun / Issue: 버전 하나를 검증한 결과
- Job: 수집·검토 작업 실행 이력
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ReviewStatus(StrEnum):
    PENDING = "pending"  # 미검토
    REVIEWED = "reviewed"  # 검토완료
    STALE = "stale"  # 재검토필요 (포털 수정일 갱신)
    FAILED = "failed"  # 수집/검증 오류 (일시적일 수 있어 다음 작업에서 재시도)
    UNAVAILABLE = "unavailable"  # 원본확인필요: 포털에 파일이 없거나(외부 링크) 목록 표기 형식과 실제 파일이 다름
    UNSUPPORTED = "unsupported"  # 검토 대상 확장자가 아님


class VersionKind(StrEnum):
    ORIGINAL = "original"
    REVISION = "revision"


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class JobKind(StrEnum):
    SYNC = "sync"  # 목록 수집 + 변경 감지
    REVIEW = "review"  # 미검토/재검토 대상 다운로드 + 검증
    FULL = "full"  # sync → review
    REVALIDATE = "revalidate"  # 다운로드 없이 저장된 최신 원본 전체를 현재 규칙으로 다시 검증 (규칙 변경 후)
    REFRESH = "refresh"  # 상태와 무관하게 검토 대상 전체를 포털에서 다시 받아 검토 (수집 항목이 늘었을 때 등)


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Dataset(TimestampMixin, Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(50))
    external_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(200))
    ext: Mapped[str | None] = mapped_column(String(20), index=True)
    list_type: Mapped[str | None] = mapped_column(String(50))
    page_url: Mapped[str | None] = mapped_column(Text)
    portal_created_on: Mapped[date | None] = mapped_column(Date)
    portal_updated_on: Mapped[date | None] = mapped_column(Date)
    portal_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    review_status: Mapped[str] = mapped_column(String(20), default=ReviewStatus.PENDING, index=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 마지막 검토가 대상으로 삼은 포털 수정일. 목록의 수정일이 이보다 크면 재검토 대상
    reviewed_portal_updated_on: Mapped[date | None] = mapped_column(Date)
    last_error: Mapped[str | None] = mapped_column(Text)
    # 담당자가 목록에서 '수작업 검토'를 체크한 시각과 그때의 포털 수정일.
    # 이후 포털 파일이 수정되면 체크는 남기되 '다시 확인 필요'로 본다 (manual_check_current)
    manual_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_checked_portal_updated_on: Mapped[date | None] = mapped_column(Date)

    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_versions.id", use_alter=True, ondelete="SET NULL")
    )
    current_version: Mapped[DatasetVersion | None] = relationship(foreign_keys=[current_version_id])
    # 최신 포털 원본(ZIP 이면 그 안의 표 전부)의 최신 검증 결과를 합친 심각도별 이슈 수 (검토해제 제외).
    # 목록 화면에서 바로 보여주고 정렬하기 위해 저장해 둔다. 검증한 적이 없으면 None
    # (version_service.refresh_dataset_counts 가 갱신)
    error_count: Mapped[int | None] = mapped_column(Integer)
    warning_count: Mapped[int | None] = mapped_column(Integer)
    info_count: Mapped[int | None] = mapped_column(Integer)
    versions: Mapped[list[DatasetVersion]] = relationship(
        back_populates="dataset",
        foreign_keys="DatasetVersion.dataset_id",
        order_by="DatasetVersion.id.desc()",
        cascade="all, delete-orphan",
    )

    @property
    def issue_counts(self) -> dict[str, int] | None:
        if self.error_count is None:
            return None
        return {
            "error_count": self.error_count,
            "warning_count": self.warning_count or 0,
            "info_count": self.info_count or 0,
        }

    @property
    def manual_check_current(self) -> bool:
        from app.services.manual_check_service import is_current

        return is_current(self.manual_checked_at, self.manual_checked_portal_updated_on, self.portal_updated_on)


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    # 포털에서 받은 파일 이름 (ZIP 이면 ZIP 이름). 수정본은 내려받을 CSV 이름
    file_name: Mapped[str] = mapped_column(Text)
    # ZIP 안의 표면 그 경로. 수정본은 고친 원본의 경로를 물려받는다 (같은 표의 버전끼리 묶고 검토해제를 공유)
    member_path: Mapped[str | None] = mapped_column(Text)
    # ZIP 안의 표인 포털 원본: ZIP 파일 전체의 sha256. 같은 다운로드에서 나온 표끼리 같은 값
    # (sha256 은 표 파일 자체의 값)
    container_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    encoding: Mapped[str] = mapped_column(String(30))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    row_count: Mapped[int] = mapped_column(Integer)
    column_count: Mapped[int] = mapped_column(Integer)
    remote_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    dataset: Mapped[Dataset] = relationship(back_populates="versions", foreign_keys=[dataset_id])
    runs: Mapped[list[ValidationRun]] = relationship(
        back_populates="version", order_by="ValidationRun.id.desc()", cascade="all, delete-orphan"
    )

    @property
    def ext(self) -> str:
        """표 파일의 형식 (저장 키의 확장자. ZIP 안의 표면 그 표의 형식, 수정본은 csv)."""
        return PurePosixPath(self.storage_key).suffix.lstrip(".").lower() or "csv"

    @property
    def table_name(self) -> str:
        """화면에 보여 줄 표 이름: ZIP 안의 표면 파일 이름, 아니면 포털 파일 이름."""
        return PurePosixPath(self.member_path).name if self.member_path else self.file_name


class ValidationRun(Base):
    __tablename__ = "validation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, default=0)
    info_count: Mapped[int] = mapped_column(Integer, default=0)
    # 규칙별 이슈 수, 컬럼 타입 추론 결과 등
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    version: Mapped[DatasetVersion] = relationship(back_populates="runs")
    issues: Mapped[list[Issue]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (Index("ix_issues_run_row", "run_id", "row_index"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"))
    rule_code: Mapped[str] = mapped_column(String(20), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    row_index: Mapped[int | None] = mapped_column(Integer)  # 0부터, 헤더 제외. None이면 컬럼/파일 단위
    column_index: Mapped[int | None] = mapped_column(Integer)  # None이면 행/파일 단위
    column_name: Mapped[str | None] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    # 자동으로 고칠 수 있으면 바꿀 값 (화면 편집에서 미리 채움). None 이면 사람이 판단
    suggestion: Mapped[str | None] = mapped_column(Text)
    # 규칙+컬럼+행 내용으로 만든 지문. 재검증/새 버전에서도 같은 문제를 같은 값으로 식별 → 검토해제 유지
    fingerprint: Mapped[str | None] = mapped_column(String(40))

    run: Mapped[ValidationRun] = relationship(back_populates="issues")


class IssueDismissal(Base):
    """담당자가 '문제 아님'으로 판단해 검토해제한 이슈. 데이터셋 단위로 지문을 저장한다."""

    __tablename__ = "issue_dismissals"
    __table_args__ = (UniqueConstraint("dataset_id", "fingerprint"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(40))
    rule_code: Mapped[str] = mapped_column(String(20))
    column_name: Mapped[str | None] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)  # 해제 당시 메시지 (이력 확인용)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Note(TimestampMixin, Base):
    """담당자 메모. 파일 전체, 또는 특정 버전의 행/셀에 남긴다.

    위치(행·열·값)는 남긴 시점 그대로 보관한다. 이후 새 버전이 생겨도 '어디서 남겼는지'를 보여주기 위함.
    """

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="SET NULL"))
    row_index: Mapped[int | None] = mapped_column(Integer)  # 0부터, 헤더 제외. None이면 파일 단위
    column_index: Mapped[int | None] = mapped_column(Integer)  # None이면 행/파일 단위
    column_name: Mapped[str | None] = mapped_column(Text)
    cell_value: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)

    dataset: Mapped[Dataset] = relationship()

    @property
    def dataset_title(self) -> str:
        return self.dataset.title


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.QUEUED, index=True)
    triggered_by: Mapped[str] = mapped_column(String(20), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
