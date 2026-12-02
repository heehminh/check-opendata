# 추가 신뢰 루트 인증서

사내망처럼 HTTPS 를 중간에서 복호화하는 보안 장비(DLP·프록시)가 있으면, 컨테이너 안의
`uv`·`npm`·수집기(httpx)가 `CERTIFICATE_VERIFY_FAILED` 로 실패합니다. 그 장비의 루트
인증서를 이 폴더에 PEM 형식 `*.crt` 로 넣으면 빌드·실행 시 컨테이너가 추가로 신뢰합니다.

- 인증서는 PC 마다 다르고 사내 자산이므로 **커밋하지 않습니다** (`.gitignore` 처리됨).
- 폴더가 비어 있으면 기존과 똑같이 동작합니다.
- 인증서를 넣거나 바꾼 뒤에는 `docker compose build` 로 다시 빌드해야 적용됩니다.

## Windows 에서 내보내기 (예: Somansa)

```powershell
$c = Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -like '*Somansa Root CA*' | Select-Object -First 1
"-----BEGIN CERTIFICATE-----`n" + [Convert]::ToBase64String($c.RawData, 'InsertLineBreaks') + "`n-----END CERTIFICATE-----" |
  Set-Content -Encoding ascii certs\somansa-root-ca.crt
```
