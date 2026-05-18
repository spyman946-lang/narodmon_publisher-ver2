@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1

REM Сброс интеграции Narodmon перед переносом / переустановкой
REM Запускайте на ПК с доступом к каталогу config Home Assistant (сетевая папка или локальный диск).

cd /d "%~dp0"
set "SCRIPT_DIR=%~dp0"
set "CONFIG_DIR=%SCRIPT_DIR%..\.."

REM Нормализуем путь config (custom_components\narodmon_publisher -> config)
for %%I in ("%CONFIG_DIR%") do set "CONFIG_DIR=%%~fI"

echo.
echo ============================================================
echo   Сброс интеграции Narodmon (narodmon_publisher)
echo   для переноса или чистой переустановки
echo ============================================================
echo.
echo Каталог интеграции: %SCRIPT_DIR%
echo Каталог config HA:  %CONFIG_DIR%
echo.

if not exist "%CONFIG_DIR%\configuration.yaml" (
    echo [ОШИБКА] Не найден configuration.yaml в:
    echo   %CONFIG_DIR%
    echo.
    echo Если bat-файл лежит не в custom_components\narodmon_publisher,
    echo запустите вручную:
    echo   python reset_integration.py "ПУТЬ\config"
    echo.
    pause
    exit /b 1
)

echo !!! ОСТАНОВИТЕ Home Assistant перед продолжением !!!
echo     Иначе при перезапуске HA перезапишет файлы .storage
echo.
echo Будет создана резервная копия в:
echo   %CONFIG_DIR%\narodmon_reset_backup\
echo.
set /p CONFIRM="Продолжить? (Y/N): "
if /I not "%CONFIRM%"=="Y" (
    echo Отменено.
    pause
    exit /b 0
)

echo.
where python >nul 2>&1
if errorlevel 1 (
    where py >nul 2>&1
    if errorlevel 1 (
        echo [ОШИБКА] Python не найден. Установите Python 3 или выполните на сервере HA:
        echo   python3 %SCRIPT_DIR%reset_integration.py %CONFIG_DIR%
        pause
        exit /b 1
    )
    py -3 "%SCRIPT_DIR%reset_integration.py" "%CONFIG_DIR%"
) else (
    python "%SCRIPT_DIR%reset_integration.py" "%CONFIG_DIR%"
)

set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    echo Сброс завершён успешно.
    echo Можно переносить папку narodmon_publisher и запускать HA.
) else (
    echo Сброс завершился с кодом %RC%.
)
echo.
pause
exit /b %RC%
