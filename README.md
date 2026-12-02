# 공공데이터 정합성 검토 서비스

[한국철도공사 공공데이터 개방 목록](https://info.korail.com/info/publicData.do?key=2910)의 데이터를 자동으로 수집해 정합성을 검토하고, 웹 대시보드에서 **어디를 고쳐야 하는지** 보여 주는 서비스입니다. 지금은 **CSV**만 검토합니다.

## 주요 기능

- **목록 동기화와 변경 감지**: 코레일 목록 API에서 데이터셋과 수정일을 수집합니다.
  - 처음 보는 데이터는 `미검토`로 등록됩니다.
  - 검토한 뒤 포털 수정일이 바뀌면 `재검토필요`로 바뀝니다.
- **자동 검토**: 공공데이터포털(data.go.kr)에서 원본 CSV를 내려받아 검증 규칙을 실행합니다.
  - 검토가 끝나면 `최근 검토일`과 `검토 기준 수정일`을 기록합니다.
  - 매일 03:00에 자동으로 실행되고, 대시보드에서 수동으로도 실행할 수 있습니다.
- **포털 컬럼 정의 대조**: data.go.kr 상세 페이지의 '데이터 항목(컬럼) 정보'(데이터타입·최대길이·표현방식)를 함께 수집해서 실제 값과 비교합니다(C001~C004). 정의는 상세 화면에서 펼쳐 볼 수 있고, 표의 컬럼 머리글 툴팁에도 표시됩니다.
- **원본확인필요 분류**: 아래 경우는 CSV 내용이 아니라 데이터 자체의 문제로 따로 분류합니다.
  - 목록에는 CSV로 표기돼 있지만 포털에 파일이 없고 외부 링크로만 제공되는 경우
  - 실제 파일이 검토할 수 없는 형식(예: 목록은 CSV인데 실제로는 xlsx)인 경우
  - 반대로 목록 표기는 달라도 실제 파일이 CSV면(예: 목록은 PNG) 그대로 검토하고, 분류가 잘못됐다는 `[자동]` 메모를 남깁니다.
- **대시보드**: 상태별 현황, 오류가 많은 순으로 정렬한 목록, 작업 진행률을 보여 줍니다.
- **상세 화면**
  - 표에서 의심 셀을 색으로 표시합니다(빨강 오류 / 노랑 경고 / 파랑 참고). 마우스를 올리면 사유가 보입니다.
  - 이슈 목록에서 항목을 클릭하면 해당 셀로 이동합니다.
- **수정 방법 두 가지**: 어느 쪽이든 결과는 **수정본** 버전으로 저장되고(원본은 보존) 바로 재검증되며, 원본과 비교해 바뀐 셀을 볼 수 있습니다.
  1. 화면의 표에서 바로 고치고 행을 삭제한 뒤 저장
  2. **엑셀로 받기**(의심 셀에 배경색과 메모 포함) → 엑셀에서 수정 → **업로드**
- **검토해제**: 담당자가 확인해 보니 문제가 아닌 항목은 체크해서 해제합니다(사유 입력 가능, 필터된 항목 일괄 해제 가능).
  - 해제한 항목은 표의 색 표시, 이슈 개수, 엑셀 색칠에서 빠집니다.
  - 해제 기록은 `규칙 + 컬럼 + 행 내용` 지문으로 저장됩니다. 그래서 재검증하거나 새 버전이 나와도 유지되고, 행 내용이 바뀌면 다시 표시됩니다.
- **내보내기**: 고친 CSV를 원본 인코딩, UTF-8, CP949 중 골라 내려받을 수 있습니다.

## 실행

Docker Desktop만 있으면 됩니다.

```powershell
docker compose up -d --build
```

- 대시보드: http://localhost:8080
- API 문서(Swagger): http://localhost:8000/docs

사내망처럼 HTTPS 검사 장비(DLP·프록시)가 있어 빌드나 수집이 `CERTIFICATE_VERIFY_FAILED` 로 실패하면, 그 장비의 루트 인증서를 `certs/` 에 넣고 다시 빌드하세요 ([certs/README.md](certs/README.md)).

처음 실행하면 대시보드에서 **전체 실행**을 누르세요. 목록 약 400건을 받고 CSV 약 280건을 검토하며, 포털에 부담을 주지 않도록 요청 간격을 두기 때문에 10분 정도 걸립니다.

### 로컬 PC에서 매일 자동 실행하기
매일 03:00에 자동 실행됩니다(`SCHEDULE_CRON`). 로컬 PC에서 돌릴 때는 아래 장치로 놓친 실행을 보완해요.
- **컨테이너 자동 재시작**: 모든 서비스에 `restart: unless-stopped`가 설정돼 있어서, Docker가 다시 뜨면 서비스도 함께 다시 뜹니다.
- **놓친 실행 따라잡기**
  - 예정 시각에 PC나 서버가 꺼져 있었으면, 서버가 다시 뜬 뒤 1분 후(`CATCH_UP_DELAY_SECONDS`) 한 번 실행합니다.
  - 절전에서 깨어난 경우에는 12시간 안(`MISFIRE_GRACE_SECONDS`)이면 늦게라도 한 번 실행합니다.
  - 이 실행들은 작업 이력에 '놓친 실행 따라잡기'로 표시됩니다.
- **PC에서 직접 해야 하는 설정**
  - Docker Desktop → Settings → General → **Start Docker Desktop when you sign in** 켜기
  - 03:00에 정확히 실행되길 원하면 Windows 전원 설정에서 그 시간에 절전으로 들어가지 않게 설정

### 백업과 복원
`backup` 서비스가 하루 한 번 프로젝트 폴더의 `backups/`에 백업합니다(`scripts/backup.sh`). 메모·검토해제·수작업 검토 체크·수정본이 모두 들어 있습니다.
- `backups/db/opendata_YYYYMMDD_HHMMSS.dump`: DB 전체. 14일(`BACKUP_KEEP_DAYS`) 지난 것은 자동 삭제
- `backups/files/`: 내려받은 원본과 수정본 파일. 새 파일만 추가로 복사
- 1시간마다 확인해 그날 백업이 없으면 만듭니다. PC가 꺼져 있었어도 켜지면 바로 그날 백업을 만듭니다.
- `backups/`는 같은 디스크에 있으니, 디스크 고장까지 대비하려면 가끔 다른 곳(NAS, 외장 디스크 등)에 복사해 두세요.

```powershell
# 지금 바로 백업
docker compose exec backup sh /backup.sh once
# 백업 목록 / 로그
docker compose exec backup ls /backups/db
docker compose logs backup
```

복원 (현재 DB 내용을 백업 시점으로 되돌립니다):

```powershell
docker compose stop backend
docker compose exec backup pg_restore -d opendata --clean --if-exists --no-owner /backups/db/opendata_YYYYMMDD_HHMMSS.dump
# 저장 파일도 사라졌다면 (docker compose down -v 등)
docker compose run --rm -v ./backups/files:/restore:ro backend sh -c "cp -rn /restore/. /data/files/"
docker compose start backend
```

> `docker compose down -v`는 DB와 저장 파일 볼륨을 지웁니다. 끌 때는 `docker compose down`이나 `stop`만 쓰세요.

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 백엔드 | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, APScheduler |
| DB | PostgreSQL 17 |
| 수집 | httpx(요청 간격 제한·재시도), selectolax, charset-normalizer(CP949/UTF-8 판별) |
| 엑셀 | openpyxl |
| 프론트 | React 18, TypeScript, Vite, TanStack Query, AG Grid Community |
| 실행 환경 | Docker Compose (db / backend / frontend(nginx)) |

## 구조

```
backend/app/
  core/config.py         설정 (환경변수로 덮어쓰기 가능: 임계값, 요청 간격, 스케줄)
  db/                    ORM 모델·세션 (Dataset, DatasetVersion, ValidationRun, Issue, Job)
  sources/               데이터 출처 어댑터
    base.py              DataSource 인터페이스  ← 새 기관 추가 시 구현
    korail.py            코레일 목록 API
    datagokr.py          data.go.kr 상세/다운로드 흐름
  parsing/               파일 형식 → Table (형식과 무관한 내부 표현)
    __init__.py          PARSERS 레지스트리   ← xlsx/json 등 추가 시 등록
  validation/
    base.py              Rule 기반 클래스
    profile.py           컬럼 타입 추론 (여러 규칙이 공유)
    rules/*.py           규칙 1개 = 클래스 1개, @register 로 자동 등록
    engine.py            규칙 실행 (DB 무관 순수 로직)
  services/              유스케이스 (목록 동기화, 검토, 수정본, 엑셀, 작업 실행기)
  api/                   FastAPI 라우터·스키마
frontend/src/
  api/                   API 클라이언트·타입·React Query 훅
  features/grid/         AG Grid (셀 하이라이트·편집)
  features/issues/       이슈 인덱스·이슈 패널
  pages/                 대시보드 / 상세 / 규칙
```

### 상태 흐름

```
(새 데이터) ─▶ 미검토 ──검토──▶ 검토완료 ──포털 수정일 갱신──▶ 재검토필요 ──검토──▶ 검토완료
                  │                                                    │
                  ├─ 파일 없음/형식 다름 ─▶ 원본확인필요 (수정일 갱신 시 재확인)
                  └─ 일시적 오류 ─▶ 수집오류 (다음 작업에서 재시도)
```

## 검증 규칙

규칙 22개. 심각도는 규칙의 기본값이고, 같은 규칙 안에서도 경우에 따라 다르게 표시될 수 있습니다(괄호 안 설명). 같은 내용을 화면 상단 **검증 규칙** 메뉴에서도 볼 수 있습니다.

**구조 (파일 형태)**

| 코드 | 규칙 | 기본 심각도 |
|---|---|---|
| S000 | 빈 파일: 헤더가 없거나 데이터 행이 하나도 없음 | 오류 |
| S001 | 헤더 이상: 빈 컬럼명, 중복 컬럼명 (컬럼명 앞뒤 공백은 경고) | 오류 |
| S002 | 열 개수 불일치: 헤더와 열 개수가 다른 행, 구분자·따옴표 오류 의심 (행 끝에 빈 열만 남은 경우는 경고) | 오류 |
| S003 | 빈 행: 모든 값이 비어 있는 행 | 경고 |
| S004 | 인코딩 깨짐: 해석할 수 없는 바이트, 대체문자(`�`) | 오류 |
| S005 | 셀 안의 줄바꿈 (보이지 않는 제어문자는 오류) | 경고 |

**값**

| 코드 | 규칙 | 기본 심각도 |
|---|---|---|
| V001 | 필수값 누락 의심: 거의 다 채워진(필수로 보이는) 컬럼의 빈칸. 기준은 전체 행 수에 따라 20행 이하 90%, 100행 이하 95%, 1,000행 이하 98%, 10,000행 이하 99.5%, 그 이상 99.9% 이상 채워진 컬럼 | 경고 |
| V002 | 타입 불일치: 숫자·날짜 컬럼에 섞인 다른 형태의 값 (열차번호 같은 코드 컬럼이나 포털 정의가 문자형인 컬럼은 경고. 포털에 숫자형으로 정의된 컬럼은 C002가 판정) | 오류 |
| V003 | 공백 이상: 값 앞뒤 공백, 연속 공백 | 경고 |
| V004 | 날짜 오류: 존재하지 않는 날짜·시각(`2023-02-30`, `25:00`). 비정상 연도와, 한 컬럼에 무기한 표기(`9999-12-31` 등)가 여러 가지 섞인 경우는 경고. 무기한 표기 자체와 `24:00`은 정상 | 오류 |
| V005 | 표기 형식 혼용: 같은 컬럼 안에서 날짜 구분자(`-` `.` `/`)나 천단위 쉼표 표기가 섞임 | 경고 |
| V006 | 결측 표기값: `-`, `null`, `N/A`, `없음`처럼 빈 값을 문자로 적은 셀 | 참고 |
| V007 | 음수 불가: 건수·인원·횟수·거리·금액 같은 수량 컬럼의 음수. 이름으로 알 수 없는 숫자 컬럼도 값의 99% 이상이 0 이상인데 음수가 섞여 있으면 경고. 증감·차이·온도·좌표처럼 음수가 정상일 수 있는 컬럼은 제외 | 오류 |
| A001 | 주소 시도명: 오타(`경뷱`→`경북`, 오류), 같은 컬럼 안의 표기 혼용(`전남`/`전라남도`, `대구`/`대구시`), 시도명 없이 시군구로 시작하는 주소 | 경고 |

**일관성**

| 코드 | 규칙 | 기본 심각도 |
|---|---|---|
| D001 | 중복 행: 값이 같은 행의 반복. 순번처럼 행 번호 역할만 하는 컬럼(1씩 증가하는 고유 정수)은 빼고 비교 | 경고 |
| D002 | 이상치 의심: 숫자 컬럼에서 사분위범위(IQR) 기준으로 크게 벗어난 값. 건수·인원·금액 같은 수량 컬럼은 큰 값이 정상일 수 있어 제외 | 참고 |
| D003 | 범주값 표기 흔들림: 공백·기호·대소문자만 다른 같은 값(`서울역` / `서울 역`) | 경고 |

**포털 정보 대조** (data.go.kr 상세 페이지의 '전체 행'과 '데이터 항목(컬럼) 정보' 기준)

| 코드 | 규칙 | 기본 심각도 |
|---|---|---|
| M001 | 행 수 불일치: 포털 '전체 행'과 실제 데이터 행 수가 다름 | 경고 |
| C001 | 컬럼 구성 불일치: 정의에 없는 컬럼 / 파일에 없는 컬럼 | 경고 |
| C002 | 데이터타입 불일치: 숫자형(NUMERIC)으로 정의된 컬럼의 숫자가 아닌 값 (천단위 쉼표·결측 표기는 경고) | 오류 |
| C003 | 최대길이 초과: 문자형은 글자 수, 숫자형은 부호·소수점·쉼표를 뺀 자릿수로 셈 | 오류 |
| C004 | 표현방식 불일치: `9` 마스크는 자릿수 상한(`9999999` = 정수 7자리까지, `999.999` = 정수 3자리·소수 3자리까지), `YYYY`는 4자리 연도, `MM`은 01~12월. 그 밖의 설명형 표현방식은 검사하지 않음 | 경고 |

### 새 규칙 추가

```python
# backend/app/validation/rules/my_rules.py
@register
class PhoneFormatRule(Rule):
    code = "V010"
    title = "전화번호 형식"
    description = "전화번호 컬럼의 형식 오류를 찾습니다."
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx):
        for p in ctx.profiles:
            if "전화" in p.name:
                for r, v in enumerate(p.values):
                    if v and not PHONE_RE.match(v):
                        yield self.issue("전화번호 형식이 아닙니다.", row=r, col=p.index, ctx=ctx, value=v)
```

파일을 추가한 뒤 백엔드를 재시작하고, 대시보드에서 **전체 재검증**을 누르면 저장된 모든 원본에 새 규칙이 적용됩니다(파일을 다시 받지 않음).

## 개발

```powershell
# 백엔드 테스트·린트
docker compose run --rm --no-deps backend sh -c "pytest -q && ruff check app tests"
# DB 스키마 변경 후 마이그레이션 생성
docker compose run --rm backend alembic revision --autogenerate -m "설명"
# 프론트 개발 서버 (핫리로드, /api 는 localhost:8000 으로 프록시)
cd frontend; npm install; npm run dev
```
