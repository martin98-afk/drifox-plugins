# 预览网页

在插件市场搜索「预览网页」，安装并启用后，让主助手「预览 index.html」或「录下动画效果」。也可以用工具搜索查找 `capture_preview`。插件通过当前会话的 bash 执行，沿用工作目录、审批、取消和超时。禁用插件后不再提供工具和预览提示。

## 安装和首次运行

市场按清单安装上游插件 [Node.js + npm 运行时](../node-runtime/) 1.0.4 或更高版本。已有合适版本时复用。上游被禁用时请先启用。预览插件优先使用上游自带的 Node，源码版上游未附带二进制时可复用系统 Node。

正式安装包包含锁定版本的 playwright-core 与 GIF 编码库，主程序不打包这些依赖。无需安装 Python Playwright，也不用手动执行 npm。通过源码安装时，首次使用会单独申请用 npm ci 恢复插件目录中的依赖。

优先复用本机 Chrome、Edge、Linux 系统 Chromium 或已有的 Playwright 无头浏览器。均不可用时，插件会通过会话 bash 单独申请下载 Chromium 无头浏览器到用户缓存。首次下载需要联网，拒绝后停止。Linux 还需要系统具备浏览器运行所需的共享库。

## 用法

- 传入项目内的相对路径 path，例如 index.html。mode 可选 image、video 或 auto。默认 auto 检查 HTML 开头 512 KiB 的常见动画标记，外部脚本的动效请指定 video。
- 每次在项目中新建 preview-* 目录，保存 1280 × 720 PNG。video 额外录制约 6 秒，优先 H.264 MP4，其次为 WebM 或 GIF。支持 libx264 的 FFmpeg 可选，可将 WebM 转为 MP4。文件通过成果栏展示，工具同时返回 Markdown。
- 仅支持项目内静态 HTML 和本地资源。页面使用独立无头浏览器，不继承账号状态，不录制声音、系统桌面或其他窗口。需要开发服务器、外部网络或登录态的页面不适用。
- 提示遵循主程序的可视化倾向。关闭提示后仍可按需调用。仅预览可信、适合分享的网页。

## 开发验证

在市场仓库根目录运行 python tools/prepare_deps.py --plugins web-preview --platform darwin 准备驱动，Windows 和 Linux 分别使用 win32 和 linux。使用 DriFox 的开发虚拟环境，将 DRIFOX_HOST_ROOT 和 PYTHONPATH 指向主仓库根目录，运行 python -m pytest plugins/web-preview/tests。编码检查另需浏览器、FFmpeg 与 ffprobe。
