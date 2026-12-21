@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ========================================================
echo   Antigravity 한국어 + WOW 패치 원본 복원
echo ========================================================
echo.

tasklist /fi "imagename eq Antigravity.exe" 2>nul | find /i "Antigravity.exe" >nul
if not errorlevel 1 (
    echo [중단] Antigravity가 실행 중입니다. 작업을 저장하고 완전히 종료한 뒤 다시 실행하세요.
    exit /b 10
)

where py >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo [오류] Python 3.10 이상을 찾을 수 없습니다.
        exit /b 2
    )
    set "PY_CMD=python"
)

set "FAILED=0"

echo [1/4] 선택형 Turbo 프로필이 적용돼 있으면 원래 권한 설정으로 복원합니다.
if exist ".unlock-state\manifest.json" (
    %PY_CMD% unlock.py restore
    if errorlevel 1 set "FAILED=1"
) else (
    echo 적용 기록 없음 - 건너뜁니다.
)

echo.
echo [2/4] 사이버보안 전역 규칙을 이전 상태로 복원합니다.
%PY_CMD% prompt_overlay.py restore
if errorlevel 1 set "FAILED=1"

echo.
echo [3/4] language_server.exe를 검증된 원본으로 복원합니다.
%PY_CMD% binary_patch.py restore
if errorlevel 1 set "FAILED=1"

echo.
echo [4/4] app.asar를 검증된 원본으로 복원합니다.
%PY_CMD% patch.py restore
if errorlevel 1 set "FAILED=1"

echo.
if "!FAILED!"=="0" (
    echo 원본 복원이 끝났습니다.
) else (
    echo 일부 복원이 중단됐습니다. 위 오류를 확인하세요. 알 수 없는 변경은 덮어쓰지 않았습니다.
)
exit /b !FAILED!
