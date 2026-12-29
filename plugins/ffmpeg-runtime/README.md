# ffmpeg-runtime

给没有安装 FFmpeg 的机器提供随包的 `ffmpeg` 与 `ffprobe` 静态二进制，安装即用。

分别核对 `ffmpeg` 与 `ffprobe`。系统缺一个时只验证缺少的命令，随包目录只剩其中一个也能补齐系统，已安装命令仍然优先。自检日志会指出缺少的具体文件。

## 为什么需要

宿主不内置 FFmpeg，但依赖 FFmpeg 的功能面很宽：

- **视频类插件**：video-shotcraft、cel-anime-film、music-studio 等直接调用
  `ffmpeg` / `ffprobe` 命令行
- **日常任务**：视频转码压缩、抽帧、提取音频、剪切拼接、字幕烧录、时长与
  流信息探测

用户机器没装 FFmpeg 时这些功能整体不可用。本插件随包分发静态 FFmpeg，
加载时注入 PATH。

## 系统已有就不覆盖

`ensure_ffmpeg()` 的优先级：

1. **系统已有 ffmpeg 与 ffprobe** → 不动 PATH（不覆盖 brew / 官方安装）
2. **系统只有一个** → 把随包目录**追加**到 PATH 末尾补齐缺失的那个
   （不改变已有命令的解析优先级）
3. 系统没有、随包完整 → 前置注入 PATH
4. 都没有 → 返回 False

## 纯后台，无界面

`components` 只声明 `tools`。注入时机是 `tools/*.py` 的 `register()`，由
ToolRegistry 首次被消费时惰性调用——启动路径上必然发生，不依赖用户开会话。

## 目录

```
ffmpeg-runtime/
  .drifox-plugin/plugin.json
  tools/ffmpeg_runtime.py     # 探测 + 注入
  opsprep/fetch_ffmpeg.py     # 三平台拉取、SHA256 校验与自检（CI 用）
  deps/<platform>/            # 二进制，CI 生成，不入库
```

## 三平台二进制来源

来自 [aidevs-pt/ffmpeg-builds](https://github.com/aidevs-pt/ffmpeg-builds)
的 `v9.1-1` release（FFmpeg 9.1），下载后按同 release 的 `SHA256SUMS` 校验：

| 平台 | 资产 | zip |
| --- | --- | --- |
| Windows x64 | `ffmpeg-9.1-windows-x64.zip` | 29.7 MB |
| Linux x64 | `ffmpeg-9.1-linux-x64.zip` | 26.1 MB |
| macOS universal | `ffmpeg-9.1-macos-universal.zip` | 50.8 MB |

落地布局（平铺在 `deps/<platform>/`）：

```
ffmpeg(.exe)  ffprobe(.exe)  BUILD.txt  licenses/  FFMPEG_VERSION.txt
```

macOS 用 universal 包同时覆盖 Apple Silicon 与 Intel，不随 CI runner 架构
漂移；准备脚本会在 macOS 上对两个二进制做 ad-hoc 重签（未签名的 arm64
二进制会被系统直接 SIGKILL）。

### 包含什么

- **编码**：H.264（libx264）、AAC、MP3（LAME）、PNG、PCM
- **解码**：FFmpeg 原生全部（H.264、HEVC、VP9、ProRes、Opus 等）+ AV1（dav1d）
- **文字与字幕**：libass、FreeType、HarfBuzz、FriBidi
- **硬件**：macOS 上 VideoToolbox / AudioToolbox

### 已知取舍

- **无网络协议**（构建用 `--disable-network`）：不能直接给 `ffmpeg` 喂
  http/rtmp 等 URL，本地文件与管道正常
- **无 ffplay**，不带播放器
- **无 HEVC/VP9/AV1 编码器**（有对应解码）：需要 H.265 等编码时请安装系统
  FFmpeg，插件不覆盖已有安装
- **Linux 需 glibc 2.35+**（Ubuntu 22.04 / Debian 12 及更新）
- **Windows/Linux 只有 x64 包**；Linux arm64 无可用构建，脚本会明确报错

## 自检

`fetch_ffmpeg.py --check`：

1. `ffmpeg` / `ffprobe` / `BUILD.txt` / `licenses/` 文件存在，Unix 上具备可执行位
2. 同平台时真跑 `ffmpeg -version` 与 `ffprobe -version` 并检查退出码与首行

## 许可

- 插件代码：MIT
- 随包二进制：GNU GPL v2 或更高（含 x264），每个归档自带 `licenses/` 与
  `BUILD.txt`（完整源码列表与 FFmpeg 配置），随包原样保留

本插件与 FFmpeg 项目无隶属关系，未被其背书。
