@echo off
rem ============================================================
rem  LosslessCut 拖拽导出 (Drag & Drop Quick Export)
rem  把视频/音频文件拖到这个 bat 上 -> 自动导出到本文件夹
rem  支持一次拖多个文件，逐个导出
rem ============================================================
rem
rem  预设说明 (PRESET):
rem    copy           无损复制（默认，不重编码，输出 原名-export.原扩展名）
rem    h264           重编码 H.264 (crf 18)，不改变 fps
rem    h264-24fps     重编码 H.264 + 24fps（AI 参考视频常用）
rem    h264-720p-24fps 重编码 H.264 + 720p + 24fps（AI 参考，体积更小）
rem  可选覆盖: --fps 30 / --crf 23 会传给 LosslessCut（见下方 EXE 调用）
rem ============================================================
chcp 65001 >nul
setlocal enabledelayedexpansion

set "OUT_DIR=%~dp0"
set "PRESET=h264-24fps"
set "EXE="

rem ---- 1) 与本脚本同目录的 LosslessCut.exe ----
if exist "%~dp0LosslessCut.exe" set "EXE=%~dp0LosslessCut.exe"

rem ---- 2) 常见安装路径 ----
if not defined EXE if exist "%LOCALAPPDATA%\Programs\lossless-cut\LosslessCut.exe" set "EXE=%LOCALAPPDATA%\Programs\lossless-cut\LosslessCut.exe"
if not defined EXE if exist "%ProgramFiles%\LosslessCut\LosslessCut.exe" set "EXE=%ProgramFiles%\LosslessCut\LosslessCut.exe"
if not defined EXE if exist "%ProgramFiles(x86)%\LosslessCut\LosslessCut.exe" set "EXE=%ProgramFiles(x86)%\LosslessCut\LosslessCut.exe"

rem ---- 3) PATH 环境变量 ----
if not defined EXE (
  for %%i in (LosslessCut.exe) do set "EXE=%%~$PATH:i"
)

if not defined EXE (
  echo [错误] 找不到 LosslessCut.exe
  echo 请把 LosslessCut.exe 放到本文件夹，或安装到默认位置。
  pause
  exit /b 1
)

if "%~1"=="" (
  echo [提示] 把一个视频或音频文件拖到这个脚本上，就会自动导出到本文件夹。
  echo 当前预设: !PRESET!
  pause
  exit /b 0
)

echo 输出文件夹: %OUT_DIR%
echo 当前预设:   !PRESET!
echo.

rem ---- 统计拖进来的文件数 ----
set "TOTAL=0"
for %%a in (%*) do set /a TOTAL+=1

rem ---- 逐个处理拖进来的文件 ----
set "IDX=0"
:next_file
if "%~1"=="" goto all_done
set /a IDX+=1
set "CUR_NAME=%~nx1"
set "CUR_PATH=%~f1"
echo ============================================
echo [!IDX!/!TOTAL!] 正在导出: !CUR_NAME!
echo ============================================
"%EXE%" --auto-export --disable-networking --preset "%PRESET%" --export-dir "%OUT_DIR%" "!CUR_PATH!"
if errorlevel 1 goto export_failed
echo [完成] !CUR_NAME!
shift
goto next_file

:export_failed
echo [失败] !CUR_NAME! 导出出错，请检查文件。
shift
goto next_file

:all_done
echo.
echo 全部导出完毕！输出文件在: %OUT_DIR%
explorer "%OUT_DIR%"
endlocal
