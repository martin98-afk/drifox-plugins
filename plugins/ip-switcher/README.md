# ip-switcher — IP 切换监控

停止时不再重复请求本地统计接口，数量栏用「—」表示当前不可用。

面板使用插件内的配置与历史模块。其他插件加载了同名模块时，仍可打开监控卡并筛选本地历史。

免费模型 API 常按出口 IP 绑定免费额度。本插件在检测到限流（HTTP 429）时自动切换本地代理池出口 IP 并重试请求。

## 查看历史

历史区显示本地保留的最近 50 条事件和失败次数。勾选「只看失败」可查看失败原因，取消勾选恢复全部记录。出口地址和历史文字均可选中复制，筛选仅在本地进行。

管理网页的提示留在页面内容内。删除代理时同一行会出现「取消」和「确认删除」，按 Esc 或切走页面可取消。

## 功能
- 🧩 monkey patch openai SDK：白名单模型请求走本地代理池
- 🔄 429 自动换 IP + 自动重试（默认 3 次，2s 退避）
- 📊 仪表盘浮动卡片：当前出口 IP、换绑历史、统计
- 🖱 手动换 IP 按钮
- ⚙️ 配置存插件自身数据目录（不随云端备份，避免污染 user-custom 与频繁上传）

## 使用
1. 安装插件后输入 `/ip-switcher` 打开仪表盘
2. 在卡片「设置」中配置白名单模型（如 `free-gpt4o`）
3. 插件自动拉起本地代理池（shadow1ng/ProxyPool），首次需等待抓取+检测代理
4. 白名单模型请求触发 429 时自动换 IP

## 配置项（.drifox/plugins/ip-switcher/data/ip-switcher.json）
- `whitelist_models`: 白名单模型名列表
- `whitelist_base_urls`: 白名单 API 地址列表
- `proxy_pool_port`: 代理池代理端口（默认 8082）
- `retry_limit`: 429 后重试次数（默认 3）
- `retry_backoff_seconds`: 重试间隔秒（默认 2）

> 旧版本数据存于 `.drifox/plugins/user-custom/ip-switcher/`，首次运行新版本会自动迁移到
> `.drifox/plugins/ip-switcher/data/` 并删除旧目录，无需手动处理。
