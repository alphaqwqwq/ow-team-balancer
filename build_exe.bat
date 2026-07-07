@echo off
chcp 65001 >nul
echo ========================================
echo  随机分队器 - 打包为 EXE
echo ========================================
echo.

set PYTHON=D:\py\python.exe

echo [1/2] 检查依赖...
%PYTHON% -m pip install customtkinter pyinstaller --quiet

echo [2/2] 使用 PyInstaller 打包...
%PYTHON% -m PyInstaller ^
    --onefile ^
    --windowed ^
    --name "随机分队器" ^
    --add-data "players.json;." ^
    --clean ^
    --noconfirm ^
    main.py

echo.
echo ========================================
echo  打包完成!
echo  EXE 文件在: dist\随机分队器.exe
echo ========================================
echo.
echo 按任意键打开 dist 文件夹...
pause >nul
start "" "dist"
