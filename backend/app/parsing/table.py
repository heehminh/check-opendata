"""표 형식 데이터의 공통 내부 표현.

파일 형식(csv, xlsx, ...)과 무관하게 검증 엔진·화면·엑셀 변환은 모두 Table 만 다룬다.
값은 원본을 보존하기 위해 전부 문자열로 유지한다 (타입 해석은 검증 규칙의 몫).
"""

from dataclasses import dataclass, field


@dataclass
class Table:
    header: list[str]
    rows: list[list[str]]  # 원본 그대로(행마다 길이가 다를 수 있음)
    encoding: str = "utf-8"
    delimiter: str = ","
    decode_errors: bool = False  # 디코딩 중 깨진 바이트를 대체문자로 바꾼 경우
    notes: list[str] = field(default_factory=list)

    @property
    def column_count(self) -> int:
        return len(self.header)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def padded_rows(self) -> list[list[str]]:
        """헤더 길이에 맞춰 부족한 칸은 빈 문자열로 채운 행 (넘치는 칸은 유지)."""
        n = self.column_count
        return [r + [""] * (n - len(r)) if len(r) < n else r for r in self.rows]

    def column_values(self, index: int) -> list[str]:
        return [r[index] if index < len(r) else "" for r in self.rows]

    def copy(self) -> "Table":
        return Table(
            header=list(self.header),
            rows=[list(r) for r in self.rows],
            encoding=self.encoding,
            delimiter=self.delimiter,
            decode_errors=self.decode_errors,
            notes=list(self.notes),
        )
