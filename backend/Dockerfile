FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    TZ=Asia/Seoul

WORKDIR /app

# 사내 HTTPS 검사 장비의 루트 인증서(certs/*.crt)를 시스템 신뢰 목록에 추가.
# uv 와 수집기(httpx)가 시스템 목록을 쓰도록 지정. 폴더가 비어 있으면 기존과 동일.
COPY --from=certs . /usr/local/share/ca-certificates/extra/
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    UV_NATIVE_TLS=1

COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py && uv pip install --system -e ".[dev]"

COPY . .

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
