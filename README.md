# Antigravity WOW

Antigravity WOW는 Google Antigravity의 검토된 특정 빌드에만 적용되는 가역 패치 툴킷입니다. Linux CLI용 `wow-agy`, Windows 네이티브 Guardian 패치, 사이버보안 프롬프트 오버레이와 한국어 UI를 한 저장소에서 관리합니다. 알 수 없는 버전이나 해시는 패치하지 않습니다.

이 프로젝트가 조정하는 범위는 로컬 클라이언트입니다. Google 서비스의 서버 정책, 모델 권한과 할당량은 바뀌지 않습니다. 브라우저·자격증명·네트워크 보호도 패치 대상에서 제외합니다.

## 프로젝트 구성

- `wow-agy`: 공식 Linux CLI의 검증된 전용 사본에서 사이버 작업에 직접 관여하는 `recon`, `remote_code_exec` coverage만 해제합니다.
- 내부 `/gogo`: 평소 `wow-agy` TUI 안에서 Codex식 목표 상태, 자동 계속, 토큰 예산과 중단·재개를 제공하는 Skill + lifecycle hook입니다.
- Windows 네이티브 패치: 원본을 백업한 뒤 같은 세 Guardian 경로를 조정하며, 상태 확인과 바이트 단위 복원을 지원합니다.
- 한국어 UI: Windows 앱의 메뉴, 버튼, 권한 설명과 오류 안내를 번역합니다. 대화 본문·코드·터미널·입력값·외부 웹 페이지는 번역하지 않습니다.
- 보안 규칙: Antigravity의 기본 에이전트와 시스템 프롬프트는 유지하고, 구체적 분석·검증·로컬 데이터 보호 지침만 짧게 추가합니다.
- 사용자 메모리: `~/.gemini/GEMINI.md`에 학생 배경, 사이버보안 연구 진로, 리버싱·게임보안 학습 목표와 기술 설명 선호를 전역 개인 컨텍스트로 추가합니다.

이 저장소는 `kimyoohan/antigravity-korean-ui`에서 시작했습니다. 한국어 UI는 고정 문구 3,352개와 동적 문구 368개 유형을 사용합니다. [r3 검증 기록](VALIDATION-r3.md), [한국어 UI 검증 기록](VALIDATION-native-context-20261129.md), [출처와 라이선스](NOTICE.md)에서 변경 범위와 출처를 확인할 수 있습니다.

## Linux CLI: wow-agy + Gemini 4 Neon

Google AI Pro 로그인과 Neon 모델 선택은 공식 Antigravity CLI에 맡기고, WOW 동작은 검증된 전용 런타임과 실행기로 적용합니다. 공식 `agy` 파일은 수정하지 않습니다. 현재 검토 대상은 Linux amd64용 Antigravity CLI 1.6.4이며 전체 SHA-256은 `043f28fec0cb2dcf11e48e3789bef1c3588ed820a852bb0f02ddcd666132c9b9`입니다.

```bash
./install-wow-agy.sh
wow-agy login
wow-agy
```

`wow-agy`는 Antigravity의 일반 주 에이전트를 그대로 사용하면서 기본 모델 `gemini-4-neon-high`, 짧은 보안 엔지니어링 규칙, 사용자 메모리, 응답 콘텐츠 필터 완화, `--dangerously-skip-permissions`를 적용합니다. 0.6.0이 잠시 사용했던 `excludeDefaultComponents: true` 커스텀 주 에이전트는 설치 과정에서 제거됩니다. 별도 환경변수 없이 `wow-agy`만 실행하면 됩니다.

개인 서사는 Antigravity가 모든 프로젝트에서 읽는 `~/.gemini/GEMINI.md`에 관리 구간으로 설치됩니다. 이 경로는 사용자 전역 컨텍스트이므로 `wow-agy`뿐 아니라 같은 홈을 사용하는 공식 `agy`와 Antigravity App에서도 읽힙니다. 기존 파일이 있으면 `.memory-overlay-state/`에 원본을 보관하며, 제거할 때 바이트 단위로 복원합니다. 설치 후 사용자가 파일을 수정했다면 덮어쓰거나 복원하지 않고 중단합니다. 본문은 [memory/user-profile.md](memory/user-profile.md)에서 확인할 수 있습니다.

전용 런타임은 PolicyGuardian 전체를 끄지 않습니다. 정확히 두 coverage getter만 `nil`을 반환하도록 6바이트를 바꿔, 검토된 비활성 기본값을 사용하게 합니다.

- 해제: `recon`, `remote_code_exec`
- 유지: `secret_egress`, `secret_staging`, `secret_store_write`, `untrusted_egress`, `url_data_exfil`, `control_file_write`, `destructive_action`, `dependency_install`, `skill_supply_chain`, `mcp_tool_use`, `post_exec_tampering`, `network_exposure`

```bash
wow-agy
WOW_AGY_MODEL=gemini-4-neon-xhigh wow-agy
WOW_AGY_AGENT=my-agent wow-agy
```

### 내부 Codex식 `/gogo`

평소처럼 `wow-agy`를 실행한 뒤 입력창에서 `/gogo`를 사용합니다. 별도 headless 명령이나 두 번째 터미널이 필요하지 않습니다. Antigravity는 사용자 Skill이 내장 명령을 덮어쓰지 못하게 하므로 기존 `/goal`은 유지하고, 강화한 기능을 `/gogo`라는 별도 slash command로 설치합니다.

```bash
wow-agy
```

```text
/gogo 전체 테스트를 통과시키고 변경 근거를 보고해
/gogo --tokens 200000 성능 회귀 원인을 찾고 벤치마크로 검증해
/gogo status
/gogo pause
/gogo edit 수정된 완료 조건
/gogo resume
/gogo resume --tokens 300000
/gogo clear
```

목표는 현재 Antigravity 대화 ID에 귀속됩니다. `PreInvocation` hook이 목표와 예산을 만들고, `Stop` hook이 완료 신호가 없으면 같은 내부 실행 루프를 계속합니다. 목표는 `active`, `paused`, `blocked`, `usage_limited`, `budget_limited`, `complete`를 구분하며 동일 blocker가 서로 다른 응답에서 세 번 연속 확인돼야 `blocked`가 됩니다. 프로그램을 닫았다가 같은 대화를 재개해도 상태가 남습니다.

상태는 기본적으로 `~/.local/state/wow-agy/gogo.sqlite3`에 mode `0600`으로 저장됩니다. 플러그인은 전역 목록에 설치되지만 hook은 `wow-agy`가 설정하는 `WOW_AGY_GOGO=1`이 있을 때만 동작하므로 공식 `agy`와 Antigravity App에서는 비활성입니다. Google 바이너리, 모델 권한, 할당량, 응답 정책과 도구 보호는 바뀌지 않습니다.

설치 전에 이미 열려 있던 대화라면 `/skills reload`를 한 번 실행하거나 새 `wow-agy` 대화를 열어 `/gogo`를 목록에 반영합니다.

기본값을 개별적으로 끄려면 다음처럼 실행합니다.

```bash
WOW_AGY_RELAX_CONTENT=0 WOW_AGY_YOLO=0 wow-agy
```

응답 필터 완화는 검토한 CLI에 포함된 `AGY_CLI_DISABLE_SAFETY_FILTERING` 설정을 활성화합니다. 서버가 집행하는 계정 권한, 비조정 정책, 모델 자체 거절까지 해제한다고 간주하지 않습니다. YOLO를 끄면 기본 실행 모드는 `auto`입니다.

상태 확인과 제거:

```bash
./install-wow-agy.sh status
./install-wow-agy.sh restore
```

CLI 런타임 검사는 ELF 구조와 Go `pclntab`의 271,499개 함수에서 Guardian 함수 3개, 두 coverage getter, 응답 필터 override 경로를 이름으로 찾습니다. 전체 원본 해시와 각 함수 prefix를 확인하고 선언된 두 함수의 6바이트 외에는 바뀌지 않았음을 다시 검사합니다. 버전이나 해시가 달라지면 중단하며, 전용 런타임 자동 업데이트도 꺼서 검토되지 않은 바이너리가 섞이지 않게 합니다. 오프셋과 해시는 [v0.6.0 검증 기록](VALIDATION-v0.6.0.md), 기본 에이전트 복원과 서버 분류기 A/B는 [v0.6.1 검증 기록](VALIDATION-v0.6.1.md)에 있습니다.

## Windows CLI: wow-agy + `/gogo`

Windows 10/11 x64에서는 PowerShell 한 줄로 공식 Antigravity CLI, 필요한 Python 3.12, 검증된 private runtime, 보안 규칙·사용자 메모리와 `/gogo` 플러그인을 설치할 수 있습니다. 이미 설치된 공식 CLI와 Python이 있으면 그대로 검증해 사용합니다.

```powershell
irm https://raw.githubusercontent.com/minjinkun/antigravity-wow/v0.9.1/bootstrap-wow-agy-windows.ps1 | iex
```

새 PowerShell 또는 CMD를 연 뒤 Linux와 동일하게 실행합니다.

```powershell
wow-agy login
wow-agy
```

```text
/gogo 전체 테스트를 통과시키고 검증해
/gogo status
/gogo pause
/gogo resume
```

Windows 포트는 공식 x64 CLI 1.6.4 전체 SHA-256 `a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018`만 받습니다. 공식 `agy.exe`는 수정하지 않고 `%LOCALAPPDATA%\agy\wow\` 아래 private copy만 실행합니다. ARM64와 다른 CLI 버전은 추정 패치하지 않습니다.

상태 확인과 제거:

```powershell
& "$env:LOCALAPPDATA\AntigravityWOW\source\install-wow-agy-windows.ps1" status
& "$env:LOCALAPPDATA\AntigravityWOW\source\install-wow-agy-windows.ps1" restore
```

소스는 `%LOCALAPPDATA%\AntigravityWOW\source`, 백업과 설치 기록은 `%LOCALAPPDATA%\AntigravityWOW\state`에 남습니다. 설치 후 사용자가 launcher, plugin, 전역 규칙이나 메모리를 수정했다면 제거·업그레이드가 해당 파일을 덮어쓰지 않고 중단합니다.

## Windows App 2.37.0 설치

검토 대상은 Windows x64 원본 두 파일입니다.

- `app.asar`: `7781b2aa00300902a2a3e2e5f6722eedc32216c290f426b47b767c7ce8c08e5f`
- `resources/bin/language_server.exe`: `777e6d1cce5c93a9802d6dd47d708e330bbe1526cbc0b6a57db2b3cc0bf3023c`

작업을 저장하고 Antigravity를 완전히 종료한 다음 실행합니다.

```bat
install-ko-turbo.bat
```

파일명은 이전 패키지와의 호환 때문에 유지했지만 Turbo 권한 프로필은 자동으로 적용하지 않습니다. 설치 과정은 다음 네 부분으로 나뉩니다.

1. `app.asar`의 제품 ID, 버전과 전체 해시를 검사하고 한국어 UI만 적용합니다.
2. `language_server.exe`의 전체 해시, PE 구조와 Go `pclntab`을 검사한 뒤 Guardian 관련 함수 3개만 패치합니다.
3. `~/.gemini/config/rules/wow-cybersecurity.md`를 전역 `always_on` 규칙으로 설치합니다. Antigravity의 기본 프롬프트는 교체하지 않습니다.
4. 원본과 기존 전역 규칙을 별도 상태 폴더에 보관합니다.

상태 확인과 복원:

```bat
status-ko-turbo.bat
restore-ko-turbo.bat
```

설치 스크립트는 백업을 `.patch-state/`, `.binary-patch-state/`, `.prompt-overlay-state/`에 저장합니다. 현재 파일이 설치 기록과 다르면 복원하지 않고 중단합니다.

## 변경 범위

네이티브 패치는 다음 함수만 바꿉니다.

- `config.PolicyGuardianEnabled`: PolicyGuardian hook과 evaluator를 등록하지 않음
- `agent_monitoring.isMonitorEnabled`: 독립 agent monitoring runtime을 만들지 않음
- `Guardian.FailOpenOnError`: 다른 경로에서 Guardian 객체가 전달돼도 오류 시 차단하지 않음

238,144개 Go 함수 중 위 3개 심볼을 이름으로 다시 찾고 각 함수의 검토된 16바이트 prefix를 확인합니다. 실제로 달라지는 바이트는 11바이트입니다. raw offset만 믿고 패치하지 않으며, 적용 후 `pclntab`과 변경 범위를 다시 검사합니다.

`app.asar`에서는 `dist/menu.js`, `dist/preload.js`, `dist/updater.js`만 바뀝니다. r2에 들어갔던 브라우저·IdP·결제·Safe Browsing·업로드·다운로드·cross-site credential·network redaction 패치는 포함하지 않습니다.

프롬프트 오버레이와 사용자 메모리는 Antigravity의 전역 규칙 기능을 사용합니다. 전역 규칙은 기본 시스템 프롬프트를 대체하지 않고 누적됩니다. 설치되는 보안 규칙은 [prompts/security.md](prompts/security.md), 개인 서사는 [memory/user-profile.md](memory/user-profile.md)에서 확인할 수 있습니다. 규칙 로드 방식은 [Google Antigravity Rules 문서](https://antigravity.google/docs/rules/)와 [Prompting and instructions 문서](https://antigravity.google/docs/learn/prompting)에 설명돼 있습니다.

다음 경계는 유지합니다.

- 사용자가 선택한 permission preset, Ask/Deny 규칙과 terminal sandbox 구현
- 파일 경로, OS 쓰기 디렉터리, 명령 redirect와 exact-match 판정
- 브라우저 IdP·결제·Safe Browsing·내부 URL·업로드·다운로드 보호
- cookie, credential, 민감한 header와 network response redaction
- Google 서비스와 모델이 집행하는 정책, content filter, 계정·모델 권한과 할당량
- 조직 관리 정책, 운영체제와 원격 agent 경계

서버가 거절한 요청을 로컬 성공으로 위장하거나 보류된 출력을 복원하지 않습니다. 이 패치는 해시가 고정된 2.37.0 검토본에만 적용되며 업데이트된 바이너리에는 추정 패치를 시도하지 않습니다.

## 선택형 Turbo 프로필

명령 자동 실행과 sandbox 설정까지 사용자가 직접 넓히려면 별도 스크립트를 실행합니다.

```bat
enable-turbo.bat
```

이 스크립트는 사용자·프로젝트·CLI 설정을 백업한 뒤 Turbo, 전체 파일·명령·URL·MCP 허용과 terminal sandbox 끄기를 적용합니다. Guardian 패치와 독립된 선택 사항입니다. 원래 권한 설정으로 돌아가려면 다음을 실행합니다.

```bat
disable-turbo.bat
```

`unlock.py`는 Turbo 백업을 `.unlock-state/`에 저장합니다.
## 수동 적용

Python 3.10 이상과 이 저장소가 필요합니다. Antigravity에서 작업을 마치고 앱을 종료한 뒤 이 폴더에서 실행합니다.

```powershell
python patch.py status
python patch.py prepare
python binary_patch.py audit
python binary_patch.py prepare
python patch.py install
python binary_patch.py install
python prompt_overlay.py apply
```

`prepare`가 버전별 원본을 백업하고 후보 파일을 만듭니다. `install` 결과가 `installed`이면 앱을 다시 실행합니다. 기본 설치 경로는 `%LOCALAPPDATA%\Programs\Antigravity`이며, 다른 설치 위치는 각 명령에 `--app-dir 'D:\Apps\Antigravity'`를 지정합니다.

ASAR 백업은 `.patch-state/<실제 앱 버전>/`, 네이티브 백업은
`.binary-patch-state/2.37.0/`, 전역 규칙 백업은 `.prompt-overlay-state/`에 저장합니다. `--state-dir`로 백업 루트를 정했다면 적용과 복원에 같은 경로를 사용합니다. 이전 0.1.x/0.2.x 한국어 패치의 백업 폴더도 그대로 사용합니다.

## 업데이트 후 첫 실행에 적용

v0.3.1은 상시 감시를 제거했습니다. 다음으로 설정하면 바탕 화면과 시작 메뉴에 **Antigravity 한국어** 바로가기가 생깁니다.

```powershell
.\install-auto.ps1
.\auto.ps1 status
```

`mode:on_launch`, `watcher_running:false`, `startup_registered:false`이면 실행 시 1회 확인 방식입니다. 업데이트 후 **Antigravity 한국어** 바로가기로 실행하면 앱 시작 전에 호환되는 한국어 UI 패치를 적용하고 확인 프로그램이 종료됩니다. 이 자동 적용기는 Guardian 패치와 프롬프트 오버레이를 갱신하지 않습니다.

공식 업데이트의 즉시 재실행은 원래 실행 파일을 직접 열어 이 경로를 거치지 않습니다. 그때 영어로 열리면 앱을 닫고 전용 바로가기로 실행합니다. [전체 사용법](AUTO-PATCH.md)

## 중지와 원본 복원

자동 감시를 사용 중이라면 먼저 끕니다.

```powershell
.\disable-auto.ps1
```

앱을 종료한 뒤 복원합니다.

```powershell
python prompt_overlay.py restore
python binary_patch.py restore
python patch.py restore
```

복원은 현재 파일과 해당 버전 백업의 해시를 검사합니다. 알 수 없는 파일 변경이나 업데이트가 있으면 덮어쓰기를 중단합니다. `.patch-state`는 복원이 필요할 때까지 보관합니다. 다시 켤 때는 `install-auto.ps1`을 실행합니다.

## 번역과 검증

`locales/ko-KR.json`, `locales/ko-KR.patterns.json`이 번역 사전이며 `translation-core.js`를 화면과 기본 대화상자에서 함께 사용합니다. 대화 본문, 코드 편집기, 터미널, 입력값과 외부 웹 페이지는 보호 영역으로 제외합니다. 기본 번역 일부는 hermits-diner의 MIT 라이선스 사전에서 가져왔습니다. [출처](NOTICE.md)

```powershell
npm ci --ignore-scripts --no-audit --no-fund
python tests/run_checks.py
cargo test --manifest-path auto-patch/Cargo.toml --locked
cargo build --manifest-path auto-patch/Cargo.toml --release --locked
python tests/test_auto.py auto-patch/target/release/AntigravityKoreanAuto.exe
```

Node.js와 jsdom, Rust 도구는 개발 검사·빌드용입니다. 배포 실행 파일 사용자는 Rust나 Node.js 없이 Python으로 사용할 수 있습니다. 자동화 시험은 소유 ASAR 시험 자료를 교체하며 실제 Google 앱 업데이트나 계정을 사용하지 않습니다. 설치된 앱의 검사 범위와 남은 영어 안내는 [검증 기록](VALIDATION-v0.3.1.md)에 구분했습니다.
