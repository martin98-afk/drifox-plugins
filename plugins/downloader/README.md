# 下载器（downloader）

任意 URL 下载与命令型下载统一管理，带跨会话任务表与实时进度卡片。

## 能力

| 工具 | 说明 |
|---|---|
| `download_file` | 下载 http(s) 链接到本地，立即返回 task_id，不阻塞对话 |
| `download_command` | 命令型下载：`git clone` / `winget install` / `pip install` / `npm install` 等，记录输出尾部 |
| `download_wait` | 等待某个任务结束（默认最多 60 秒），返回最终状态 |
| `download_cancel` | 取消进行中的任务 |
| `download_list` | 列出最近任务与状态统计 |

任务队列在进程内运行，状态落 `plugin_data/downloader/tasks-YYYY-MM-DD.jsonl`，重启后仍能查到历史。

## 界面

输入 `/downloader` 或从侧边栏插件列表打开下载器卡片：任务列表、实时进度、速度、取消按钮。卡片可见时才轮询（0.5 秒一次），关闭即停。

## 配置

「设置 → 插件 → 下载器」：

| 项 | 说明 |
|---|---|
| 默认下载目录 | 留空用系统下载目录下的 `Drifox` 文件夹 |
| 最大并发下载数 | 1~8，默认 3 |
| 单任务限速（KB/s） | 0 表示不限速 |
| 读写块大小（KB） | 默认 256 |
| 历史任务保留天数 | 默认 7，0 表示不自动清理 |
| 完成时弹通知 | 默认开 |

## 说明

- 只用标准库（`urllib` / `subprocess`），不引入第三方依赖。
- `download_command` 声明为 `dangerous`：它会执行任意命令，权限卡片会单独确认。
- 下载失败会保留 `.part` 文件之外的原状，错误信息写进任务记录。
