@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
) else (
    set "PY_CMD=python"
)

echo [한국어 UI 패치]
%PY_CMD% patch.py status
echo.
echo [로컬 Guardian 패치]
%PY_CMD% binary_patch.py status
echo.
echo [사이버보안 프롬프트 오버레이]
%PY_CMD% prompt_overlay.py status
echo.
echo [선택형 Turbo 권한 프로필]
%PY_CMD% unlock.py status
exit /b 0
