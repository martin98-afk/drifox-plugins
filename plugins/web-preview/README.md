# 预览网页

在插件市场搜索「预览网页」，安装并启用后，让主助手「预览 index.html」或「录下动画效果」。也可以用工具搜索查找 `capture_preview`。插件通过当前会话的 bash 执行，沿用工作目录、审批、取消和超时。禁用插件后不再提供工具和预览提示。

## 运行条件

优先复用本机 Python 及其 Playwright。当前 Python 缺包时，macOS 和 Linux 尝试系统默认路径下的 python3，Windows 尝试 py -3。优先使用 Playwright Chromium，未安装时尝试本机 Google Chrome。插件不捆绑或自动下载浏览器和 Python 依赖。

若提示缺少 Playwright，请在会话命令环境运行以下第一条命令。已有 Chrome 可以跳过第二条。Windows 将 python3 换为 python。

    python3 -m pip install playwright
    python3 -m playwright install chromium

## 用法

- 传入项目内的相对路径 path，例如 index.html。mode 可选 image、video 或 auto。默认 auto 检查 HTML 开头 512 KiB 的常见动画标记，外部脚本的动效请指定 video。
- 每次在项目中新建 preview-* 目录，保存 1280 × 720 PNG。video 额外录制约 6 秒，优先 H.264 MP4，其次为 WebM 或 GIF。可选 FFmpeg 和 Pillow 提供转码或回退能力。文件通过成果栏展示，工具同时返回 Markdown。
- 仅支持项目内静态 HTML 和本地资源。页面使用独立无头浏览器，不继承账号状态，不录制声音、系统桌面或其他窗口。需要开发服务器、外部网络或登录态的页面不适用。
- 提示遵循主程序的可视化倾向。关闭提示后仍可按需调用。仅预览可信、适合分享的网页。

## 开发验证

使用 DriFox 的开发虚拟环境，将 DRIFOX_HOST_ROOT 和 PYTHONPATH 指向主仓库根目录，运行 python -m pytest plugins/web-preview/tests。真实视频编码检查另需 Playwright、浏览器、FFmpeg 与 ffprobe。
