#!/bin/sh
# 하루 한 번 DB 와 저장 파일을 호스트의 backups/ 폴더로 백업한다 (docker-compose 의 backup 서비스).
#
# - DB: backups/db/opendata_YYYYMMDD_HHMMSS.dump (pg_dump 커스텀 형식, 압축됨). BACKUP_KEEP_DAYS 일 지난 것은 삭제
# - 파일: backups/files/ 에 저장소(내려받은 원본·수정본)를 그대로 복사. 파일명이 내용 해시라 새 파일만 복사된다
# - 1시간마다 확인해서 '오늘 백업'이 없으면 만든다. PC 가 꺼져 있었어도 켜지면 그날 백업을 바로 만든다
#
# 바로 한 번 실행: docker compose exec backup sh /backup.sh once
# 복원 방법: README 의 '백업과 복원' 참고
set -u

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
DB_DIR=/backups/db
FILES_DIR=/backups/files

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [backup] $*"; }

backup_once() {
  mkdir -p "$DB_DIR" "$FILES_DIR"
  out="$DB_DIR/opendata_$(date +%Y%m%d_%H%M%S).dump"
  if pg_dump -Fc -f "$out.tmp"; then
    mv "$out.tmp" "$out"
    log "DB 백업 완료: $(basename "$out") ($(du -h "$out" | cut -f1))"
  else
    rm -f "$out.tmp"
    log "DB 백업 실패 (1시간 뒤 다시 시도)"
    return 1
  fi
  # 내용 해시 이름이라 같은 이름이면 같은 파일 → 없는 것만 복사
  copied=0
  for src in $(cd /data/files && find . -type f ! -name '*.tmp'); do
    if [ ! -e "$FILES_DIR/$src" ]; then
      mkdir -p "$(dirname "$FILES_DIR/$src")"
      cp "/data/files/$src" "$FILES_DIR/$src" && copied=$((copied + 1))
    fi
  done
  log "저장 파일 백업: 새 파일 ${copied}개 복사"
  find "$DB_DIR" -name 'opendata_*.dump' -mtime +"$KEEP_DAYS" -exec rm -f {} \; -exec echo "  오래된 백업 삭제: {}" \;
}

if [ "${1:-}" = "once" ]; then
  backup_once
  exit $?
fi

log "시작: 매일 1회 백업, DB 백업 ${KEEP_DAYS}일 보관"
while true; do
  if ! ls "$DB_DIR"/opendata_"$(date +%Y%m%d)"_*.dump >/dev/null 2>&1; then
    backup_once
  fi
  sleep 3600
done
