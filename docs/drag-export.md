# 快速导出（Drag & Drop Quick Export）

**定制功能**：把视频/音频文件直接拖到 Windows 文件夹里的一个 `.bat` 文件上，LosslessCut 自动以**无损复制**（不重新编码）方式把整个文件导出到该文件夹，完成后自动退出并弹出文件夹。

适用于：手机视频批量导到电脑、快速整理素材、把任意目录的视频无损"过一遍"。

## 用法（Windows）

1. 下载 Windows 版 LosslessCut（见下方"获取安装包"），安装或解压。
2. 把仓库里的 [`win/`](../win/) 下任意一个 bat 复制到目标文件夹（比如 `D:\视频导出`）：
   - **`拖拽导出.bat`** — 默认**无损复制**（不重编码）
   - **`拖拽导出24fps.bat`** — **重编码 H.264 + 24fps**（AI 参考视频首选）
   - **`拖拽导出重编码.bat`** — 重编码 H.264（保持原 fps）
   - bat 会依次在：自身所在目录 → `%LOCALAPPDATA%\Programs\lossless-cut` → `%ProgramFiles%\LosslessCut` → `PATH` 中查找 `LosslessCut.exe`；也可以直接把 exe 放到 bat 同目录。
3. **把一个或多个视频文件拖到 bat 上**，松开鼠标即可。导出完成后自动打开文件夹。

## 预设（--preset）

| 预设 | 行为 | 输出 |
| --- | --- | --- |
| `copy`（默认） | 无损复制全部流，走 LosslessCut 正常导出管线 | `原名-export.原扩展名` |
| `h264` | 重编码 H.264（crf 18, fast），不改 fps，音频/字幕复制 | `原名-h264.mp4` |
| `h264-24fps` | 重编码 H.264 + **强制 24fps**（AI 参考） | `原名-24fps.mp4` |
| `h264-720p-24fps` | 重编码 H.264 + 720p + 24fps（AI 参考小体积） | `原名-720p-24fps.mp4` |

编码预设由**主进程直接调 ffmpeg** 执行（不启动 GUI 窗口，更快更稳），音频/字幕流原样复制，输出统一 `.mp4`（`-movflags +faststart`），已存在则覆盖。

可选覆盖参数（编码预设下）：`--fps 30` 覆盖帧率、`--crf 23` 覆盖画质（越小越清晰越大）。想自定义预设时直接改 bat 顶部的 `PRESET` 变量，或手动加参数。

## 命令行用法（不依赖 bat）

```bat
rem 无损复制
LosslessCut.exe --auto-export --export-dir "D:\输出" "D:\input\video.mp4"
rem 24fps AI 参考
LosslessCut.exe --auto-export --preset h264-24fps --export-dir "D:\输出" "D:\input\video.mp4"
rem 自定义 fps + 画质
LosslessCut.exe --auto-export --preset h264 --fps 30 --crf 23 --export-dir "D:\输出" "D:\input\video.mp4"
```

参数：

| 参数 | 说明 |
| --- | --- |
| `--auto-export` | 静默模式：打开文件 → 整片无损导出 → 退出（不弹窗口） |
| `--export-dir <目录>` | 输出目录（缺省 = 输入文件所在目录） |
| `--export-template <模板>` | 输出文件名模板（缺省 `${FILENAME}-export${EXT}`，如 `video-export.mp4`）。支持 `${FILENAME}` `${EXT}` `${CUT_FROM}` `${CUT_TO}` `${EPOCH_MS}` 等变量 |
| `--disable-networking` | 跳过更新检查，启动更快（bat 里已默认带上） |

支持一次传入多个文件，逐个导出。

## 行为细节

- 复用 LosslessCut 正常的导出管线：默认复制全部音视频流、保持原封装格式（mp4/mkv/ts 等原样）、保留元数据。
- 不修改用户设置（输出目录/模板是**临时**覆盖，退出即失效，不会写进配置文件）。
- 导出成功 → 退出码 0 + 系统通知；失败 → 退出码 1 + 系统通知；2 分钟未开始 / 30 分钟未完成自动放弃退出。
- 有窗口版的 LosslessCut 正在运行时也不冲突（自动导出会开独立实例）。

## 本地开发

```bash
yarn install
yarn download-ffmpeg-win32-x64   # 或其他平台
yarn build
yarn start -- --auto-export --export-dir ./out-test ./some/video.mp4
```

## 获取 Windows 安装包

在 GitHub 仓库 **Actions** 页找到 **Build LosslessCut (Windows)** workflow → `Run workflow`（或直接推送到 main 自动构建）→ 下载 `LosslessCut-win-x64` artifact（zip，解压即用），里面已包含 `拖拽导出.bat`。

---

# AI 接口（HTTP API + MCP）

快速导出支持两种 AI 调用方式，方便 AI CLI（Codex / Claude Code / Hermes 等）直接调用。

## 1. HTTP API

启动 LosslessCut 时带 `--httpApi <port>`（GUI 或静默都行）：

```bat
LosslessCut.exe --httpApi 8080
```

然后调用（本机 127.0.0.1，仅限本机程序访问，浏览器跨域会被 403）：

```bash
curl -X POST http://127.0.0.1:8080/api/export \
  -H 'Content-Type: application/json' \
  -d '{"inputPath":"D:\\videos\\input.mp4","outputDir":"D:\\out","preset":"h264-24fps"}'
```

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `inputPath` | string（必填） | 输入视频/音频文件路径 |
| `outputDir` | string | 输出目录（缺省 = 输入文件目录，不存在自动创建） |
| `preset` | string | `copy`（默认）/ `h264` / `h264-24fps` / `h264-720p-24fps` |
| `fps` | number | 覆盖输出帧率（编码预设） |
| `crf` | number | 覆盖画质，越小越清晰（编码预设，默认 18） |

**响应**（同步，导出完成后返回，大文件需等待）：
```json
{ "ok": true, "outputPath": "D:\\out\\input-24fps.mp4" }        // 成功
{ "ok": false, "error": "..." }                                  // 失败（400/500）
```

`--httpApi` 还能和 GUI 一起用：开着 LosslessCut 窗口的同时，AI 也能调用导出。

## 2. MCP Server（推荐给 AI CLI）

仓库自带零依赖 MCP server：`mcp/losslesscut_mcp.py`（Python 标准库，stdio JSON-RPC）。

**工具**：`quick_export(input_path, output_dir?, preset?, fps?, crf?)` —— 参数同 HTTP API。

**注册方式**：

```bash
# Claude Code
claude mcp add losslesscut -- python3 /path/to/losslesscut_mcp.py

# Hermes
hermes mcp add losslesscut --command python3 --args /path/to/losslesscut_mcp.py
```

**执行模式**（MCP server 自动选择）：
1. 设置环境变量 `LOSSLESSCUT_API_URL=http://127.0.0.1:8080` → 走 HTTP API（适合常驻实例，最快）
2. 否则直接启动 LosslessCut 子进程（`--auto-export`），无需常驻服务；可执行文件查找顺序：`LOSSLESSCUT_EXE` 环境变量 → 脚本旁 → `/Applications` → PATH

## 3. 快速导出内部实现

| 模式 | 实现 | 输出命名 |
| --- | --- | --- |
| 全部预设（CLI / bat / HTTP / MCP） | 主进程直接调 ffmpeg（不弹窗口） | 见下表 |

| 预设 | 输出 |
| --- | --- |
| `copy` | `原名-export.原扩展名`（`-c copy`） |
| `h264` | `原名-h264.mp4` |
| `h264-24fps` | `原名-24fps.mp4` |
| `h264-720p-24fps` | `原名-720p-24fps.mp4` |

三种入口（bat / HTTP / MCP）共用 `src/main/quickExport.ts`，行为一致。`--export-dir` 不存在时会自动创建。
