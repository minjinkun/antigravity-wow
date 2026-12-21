@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   Antigravity 2.37 한국어 + WOW 보안 엔지니어링 패치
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

echo [1/5] app.asar 원본 해시를 검사하고 한국어 UI 패치를 준비합니다.
%PY_CMD% patch.py prepare
if errorlevel 1 exit /b 1

echo.
echo [2/5] language_server.exe 심볼과 원본 해시를 검사하고 네이티브 패치를 준비합니다.
%PY_CMD% binary_patch.py prepare
if errorlevel 1 exit /b 1

echo.
echo [3/5] app.asar 패치를 설치합니다.
%PY_CMD% patch.py install
if errorlevel 1 exit /b 1

echo.
echo [4/5] language_server.exe 네이티브 패치를 설치합니다.
%PY_CMD% binary_patch.py install
if errorlevel 1 exit /b 1

echo.
echo [5/5] 기본 프롬프트를 보존하는 사이버보안 전역 규칙을 설치합니다.
%PY_CMD% prompt_overlay.py apply
if errorlevel 1 exit /b 1

echo.
echo 설치가 끝났습니다. 일반 권한, 샌드박스, 브라우저, 자격증명 보호는 유지됩니다.
echo Turbo 권한 프로필은 자동 적용하지 않습니다. 필요할 때 enable-turbo.bat를 실행하세요.
echo 서버 정책, 조직 관리자 정책, 계정 권한은 변경되지 않습니다.
echo 상태 확인: status-ko-turbo.bat
echo 원본 복원: restore-ko-turbo.bat
exit /b 0
