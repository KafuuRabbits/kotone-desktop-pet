@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

cd /d "%~dp0"
title Kotone 桌面宠物启动器

echo ==================================================
echo      Kotone 圣诞棉花娃娃桌面宠物 启动中...
echo ==================================================
echo.

:: 自动检测可用的 Python 3.10+ 解释器（避开失效的 Windows Store 占位符）
set "PY_CMD="
set "PYW_CMD="

for %%C in ("py -3" "python" "python3") do (
    if not defined PY_CMD (
        %%~C -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if !errorlevel! equ 0 (
            set "PY_CMD=%%~C"
        )
    )
)

:: 兜底检测常见本地安装路径
if not defined PY_CMD (
    for %%V in (313 312 311 310 314) do (
        if not defined PY_CMD (
            if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
                "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
                if !errorlevel! equ 0 (
                    set "PY_CMD="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe""
                )
            )
        )
    )
)

if not defined PY_CMD (
    echo [错误] 未检测到可用的 Python 3.10+ 环境！
    echo.
    echo 正在尝试通过 winget 安装 Python 3.12（若不需要可直接关闭窗口）...
    where winget >nul 2>&1
    if !errorlevel! equ 0 (
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        echo.
        echo 请在安装完成后重新双击 run.bat 启动 Kotone。
    ) else (
        echo 请先从官网安装 Python 3.10 或更高版本：https://www.python.org/downloads/
        echo 安装时请务必勾选 "Add python.exe to PATH"。
    )
    echo.
    pause
    exit /b 1
)

echo [1/3] 已找到 Python 环境：%PY_CMD%

:: 检查依赖是否已安装
%PY_CMD% -c "import PyQt6, PIL, numpy" >nul 2>&1
if %errorlevel% neq 0 (
    echo [2/3] 正在安装所需依赖（PyQt6, Pillow, numpy）...
    %PY_CMD% -m pip install --upgrade pip >nul 2>&1
    %PY_CMD% -m pip install -r "%~dp0requirements.txt"
    if !errorlevel! neq 0 (
        echo [提示] 默认源安装较慢或失败，切换清华镜像源重试...
        %PY_CMD% -m pip install -r "%~dp0requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
        if !errorlevel! neq 0 (
            echo.
            echo [错误] 依赖安装失败，请检查网络连接后重试。
            pause
            exit /b 1
        )
    )
) else (
    echo [2/3] 依赖库已就绪。
)

echo [3/3] 正在唤醒 Kotone 桌宠...

:: 获取无黑框的 pythonw.exe 路径以静默后台运行
for /f "usebackq delims=" %%I in (`call %PY_CMD% -c "import os, sys; p = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'); print(p if os.path.isfile(p) else '')"`) do (
    set "PYW_CMD=%%I"
)

if defined PYW_CMD (
    start "" "%PYW_CMD%" "%~dp0main.py"
) else (
    start "" %PY_CMD% "%~dp0main.py"
)

exit /b 0
