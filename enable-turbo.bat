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

echo 사용자·프로젝트·CLI 권한 설정을 백업하고 선택형 Turbo 프로필을 적용합니다.
%PY_CMD% unlock.py apply
if errorlevel 1 exit /b 1
echo 적용했습니다. 이 프로필은 Guardian 바이너리 패치와 별개입니다.
exit /b 0
