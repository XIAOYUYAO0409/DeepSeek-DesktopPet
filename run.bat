@echo off
chcp 65001 > nul
setlocal

rem 大肥鱼桌面宠物启动脚本
rem 使用 managed python 3.13.12 + venv 环境

set "PY=C:\Users\Administrator\.workbuddy\binaries\python\versions\3.13.12\python.exe"
set "VENV=C:\Users\Administrator\.workbuddy\binaries\python\envs\default"
set "PY_EXE=%VENV%\Scripts\python.exe"

rem 如果 venv 还没装依赖，先装
if not exist "%VENV%\Scripts\python.exe" (
    echo [大肥鱼] 正在创建虚拟环境...
    "%PY%" -m venv "%VENV%"
    if errorlevel 1 (
        echo [大肥鱼] 创建虚拟环境失败
        pause
        exit /b 1
    )
    "%PY_EXE%" -m pip install --upgrade pip
    "%PY_EXE%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo [大肥鱼] 依赖安装失败
        pause
        exit /b 1
    )
) else (
    rem 检查关键依赖是否已装
    "%PY_EXE%" -c "import PySide6, PIL" 2>nul
    if errorlevel 1 (
        echo [大肥鱼] 正在安装依赖...
        "%PY_EXE%" -m pip install -r "%~dp0requirements.txt"
    )
)

echo [大肥鱼] 启动中...
"%PY_EXE%" "%~dp0desktop_pet.py"
endlocal
