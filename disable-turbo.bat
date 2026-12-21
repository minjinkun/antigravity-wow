@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

tasklist /fi "imagename eq Antigravity.exe" 2>nul | find /i "Antigravity.exe" >nul
if not errorlevel 1 (
    echo [중단] Antigravity를 완전히 종료한 뒤 다시 실행하세요.
    exit /b 10
)

where py >nul 2>&1
if not errorlevel 1 (set "PY_CMD=py -3") else (set "PY_CMD=python")

echo 선택형 Turbo 프로필을 적용 전 권한 설정으로 복원합니다.
%PY_CMD% unlock.py restore
exit /b %errorlevel%
