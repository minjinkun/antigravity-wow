# Antigravity 2.37.0 WOW r3 검증 기록

검증일: 2026-12-01
대상: Windows x64 Antigravity App 2.37.0

## 원본

- `app.asar`: `7781b2aa00300902a2a3e2e5f6722eedc32216c290f426b47b767c7ce8c08e5f`
- `resources/bin/language_server.exe`: `777e6d1cce5c93a9802d6dd47d708e330bbe1526cbc0b6a57db2b3cc0bf3023c`

실제 설치본의 두 해시는 검증이 끝난 뒤에도 위 원본 값과 같았습니다. r3를 설치하지 않고 후보 파일만 만들고 검사했습니다.

## ASAR 결과

- 패치 후보 SHA-256: `f54ce4a3a22577472fc3a9fbb6075ac7a19b9929233d9754aa4a62de79d3c438`
- ASAR 항목 792개 검증
- 변경 파일: `dist/menu.js`, `dist/preload.js`, `dist/updater.js`
- 브라우저, guest frame, credential, network sanitizer 모듈 변경 없음

## 언어 서버 결과

- 패치 후보 SHA-256: `c5c44bdb9fdde88202000bfdc8af4986ad9e93889531d7ae5735c079527374a3`
- Go 함수 238,144개 해석
- 변경 함수 3개, 변경 바이트 11개
- `config.PolicyGuardianEnabled`: `false` 반환
- `agent_monitoring.isMonitorEnabled`: `false` 반환
- `Guardian.FailOpenOnError`: `true` 반환

각 함수는 Go 심볼 이름과 검토된 16바이트 prefix로 확인했습니다. 변경 후 `pclntab`을 다시 해석했고 선언한 함수 prefix 밖의 변경은 없었습니다.

## 프롬프트 오버레이

- 설치 대상: `~/.gemini/config/rules/wow-cybersecurity.md`
- 활성화 방식: 전역 `always_on` 규칙
- 생성 파일 SHA-256: `6a8e89f388f91758fa97fb9c682a40b7f322e2feebf41c60c770609eec25c016`
- 기존 규칙이 있는 경우 byte-identical 복원 확인
- 설치 후 사용자가 규칙을 수정하면 덮어쓰지 않고 복원 중단 확인
- Antigravity 기본 프롬프트 교체 없음

## 회귀 시험

`python tests/run_checks.py` 결과:

- Python 회귀 시험 35개 통과
- 한국어 UI JavaScript 검사 13개 통과
- native dialog JavaScript 검사 9개 통과
- 원본 ASAR와 언어 서버를 대상으로 한 reviewed-build 검사 통과
