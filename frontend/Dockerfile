FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
# 사내 HTTPS 검사 장비의 루트 인증서(certs/*.crt)가 있으면 npm 이 추가로 신뢰
RUN --mount=type=bind,from=certs,target=/tmp/certs \
    if ls /tmp/certs/*.crt >/dev/null 2>&1; then \
      cat /tmp/certs/*.crt > /tmp/extra-ca.pem && export NODE_EXTRA_CA_CERTS=/tmp/extra-ca.pem; \
    fi; \
    npm ci || npm install
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
