# 更新记录

## 1.1.0

- 清单声明上游插件 node-runtime 1.0.4 及以上。正式包自带 Node 版 Playwright 驱动，移除对外部 Python 和 Python Playwright 的要求。
- 复用本机 Chrome、Edge 或 Chromium。缺少浏览器时单独申请下载无头 Chromium。
- 保留 PNG、MP4、WebM 和 GIF，预览仍走当前会话的命令审批。

## 1.0.0

- 将预览网页从内置成果栏拆分为可单独安装的工具，保留截图、动效录制和成果登记。
- 虚拟环境缺少 Playwright 时尝试系统 Python，支持复用本机 Chrome。
