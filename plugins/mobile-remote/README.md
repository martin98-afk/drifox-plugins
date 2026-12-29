# 手机远程对话

用手机浏览器扫码连接 DriFox，在电脑已有的对话里发消息、停止生成、打开历史会话、处理工具授权和回答提问。电脑需要保持唤醒，DriFox 和远程服务需要保持运行。

## 保存与撤销

服务和局域网开关即时生效。端口、刷新间隔和固定公网地址可一起编辑，提示有未应用的修改时，可点「撤销编辑」还原，或点「保存并应用」一次写入。固定地址须为 HTTPS 根地址。校验未通过会选中错误地址，保存失败会保留输入。服务重新配置期间请等按钮恢复后再操作。

「全部吊销」需在设备列表原位确认。确认期间设备清单变化时须重新核对。保存提示紧邻「保存并应用」。手机端在「项目与会话」面板中显示加载、切换或断开失败原因，关闭面板会清除提示。

## 同一 Wi-Fi 扫码

1. 在电脑的「设置 → 插件 → 手机远程对话」启用服务。
2. 打开「允许局域网访问」。开关会立即重启服务并显示地址，如需同时修改端口或刷新间隔，再点「保存并应用」。在「访问地址」中选手机能访问的网卡地址。
3. 用手机相机扫「扫码连接」。浏览器会自动使用一次性配对码，进入当前桌面对话。也可以复制访问地址，在手机上输入六位码。
4. 输入支持全角数字和带空格、短横线的配对码。提交期间按钮会显示连接进度，过期后按页面提示在电脑上重新生成。
5. 配对码五分钟有效，仅能使用一次。给另一台手机连接、二维码过期或连续五次输错时，在电脑点「重新生成」。

局域网直连使用 HTTP，适合受信任的 Wi-Fi。默认监听 127.0.0.1，只供本机及本机上的隧道访问。若手机扫局域网码后打不开，确认选择的是 Wi-Fi 网卡，并检查访客网络隔离及电脑防火墙。

## 在外面使用手机流量

| 方式 | 电脑端设置 | 手机端使用 |
|---|---|---|
| Cloudflare Quick Tunnel（临时） | 安装 cloudflared，启用服务并点「开启临时公网」。等待地址出现。 | 扫新出现的 HTTPS 地址对应的二维码。无需账号或域名。每次重开会获得新地址。 |
| Cloudflare Tunnel（固定域名） | 在 Cloudflare 为命名隧道配置公开主机名，服务指向本机插件端口。将公开 HTTPS 根地址填入「固定公网地址」并保存。 | 选这个地址扫码，之后可从同一网址重连。 |
| Tailscale Serve（私有访问） | 电脑和手机加入同一 tailnet。在电脑运行 tailscale serve，反向代理到本机插件端口。保存命令显示的 HTTPS 根地址。 | 手机连接 Tailscale 后扫码。 |
| Tailscale Funnel / ngrok（公网） | 根据服务商要求开通 Funnel 或登录 ngrok，将 HTTPS 入口映射到本机插件端口，保存返回的根地址。 | 选择该地址扫码。访问取决于服务商的域名、账号策略和网络可达性。 |

在 macOS 上可运行 `brew install cloudflared`。其他系统按官方说明安装，把可执行文件加入 DriFox 进程可用的 PATH。默认代理目标是 `http://127.0.0.1:8766`。公网隧道可以保持局域网开关关闭。固定地址由用户在对应服务商配置和管理，设置卡只负责选址和配对。

Cloudflare Quick Tunnel 用于临时访问，提供方不支持 SSE，手机会自动改用约 1.5 秒一次的状态请求。点「关闭临时公网」、关闭插件服务或退出 DriFox 会结束插件启动的临时隧道。需要长期固定入口时使用命名隧道。电脑上已有 cloudflared 配置时，Quick Tunnel 可能无法启动，请按官方说明处理或使用固定地址。

服务商文档：[Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) · [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/) · [Tailscale Serve](https://tailscale.com/kb/1242/tailscale-serve) · [Tailscale Funnel](https://tailscale.com/kb/1311/tailscale-funnel) · [ngrok HTTP](https://ngrok.com/docs/universal-gateway/http)

## 手机操作

- 顶部「当前项目」显示正在查看的窗口所属项目。点「项目与会话」里的「全部项目」可筛选历史；点具体会话后，首页项目名随会话更新。宿主尚未提供归属信息时显示「项目名暂不可用」。
- 点输入区的「附件」，从手机选择照片或文件。可继续添加，也可点文件名旁的 × 移除。可只发附件，或输入说明后一起发送。每条最多 8 个文件，合计不超过 16 MiB。待发附件按会话暂存在当前页面，发送失败时保留，刷新页面后需重选。

- 点输入框左侧「模型」，选择服务商和聊天模型，再点「应用到当前窗口」。下一次回复使用新模型，正在生成的回复沿用原模型。可选模型来自电脑上已配置的聊天服务商。
- 手机对话会过滤宿主内部 hook 通知，历史分页与实时更新使用同一组可见消息编号。独立用户轮次及普通团队任务邮件按桌面显示规则保留。

- 默认跟随电脑，可从顶部下拉框固定查看另一个会话（含切走后仍在后台输出的会话）。会话关闭后会回到存活会话。首次展示最近 60 条，上翻点「查看更早消息」可每次继续读取 60 条并保持阅读位置。
- 网络中断时会显示重连栏，可点「立即重试」。恢复连接前可以继续编辑草稿。浏览器限制本地存储时，配对仅在当前页面生效，刷新后需重新配对。
- 在底部发送消息。发送失败时保留草稿，生成中可点「停止」。工具授权与提问出现在输入框上方，多题卡可逐题选择或填写答案。
- 「项目与会话」可选择电脑上的项目，包括空项目。选择后可按标题搜索、每次加载 30 条历史记录，或点「在此项目新建」。新建会调用电脑端切换项目的操作，桌面也会切到该项目。「全部项目」下的新建操作作用于当前窗口。
- 手机按会话在当前浏览器标签页保留草稿，刷新或切换会话可继续输入；断开配对会清除草稿。回复支持标题、粗体、列表和代码块；工具输出可展开，上翻阅读后可点「回到最新」。
- 点击历史记录即可恢复对应对话。支持 session.focus 的宿主优先复用已开窗口，已关闭的记录可恢复到新标签；旧版宿主仅支持在当前桌面窗口切历史。
- 「断开此设备」吊销当前手机的凭证。「全部吊销」或关闭服务后需要重新配对。扫码邀请保存在 URL 片段中，页面打开时清除。设备凭证通过认证请求头使用。
- HTTPS 支持离线打开页面外壳。查看会话和执行动作需要能连到电脑。

## 安装与配置

从 DriFox 插件市场安装发行包。源码安装时，将插件目录复制到正在使用的实例数据目录，并将二维码依赖安装到插件目录的 deps 子目录。macOS 打包版通常使用 ~/Library/Application Support/Drifox/.drifox/plugins/。更多路径见[插件发现与加载](../../docs/plugin-registry.md)。

```bash
python3 -m pip install --target plugins/mobile-remote/deps segno==1.6.6
```

| 配置 | 默认 | 用途 |
|---|---|---|
| enabled | false | 启停远程服务 |
| port | 8766 | TCP 监听端口，可选 1024–65535 |
| lan_access | false | 开启后监听 0.0.0.0 |
| public_url | 空 | 外部已配置的 HTTPS 根地址 |
| poll_ms | 400 | SSE 推送期间电脑端读取消息的间隔，可选 100–3000 毫秒 |

## 实现与验证

- mobile_remote_core 负责 HTTP、配对凭证、事件和临时隧道。ui/dispatch.py 将会话与窗口操作投递到 Qt 主线程。设置卡用 segno 在本机生成二维码。
- web/index.html、chat.css 和 chat.js 提供手机页，sw.js 仅缓存静态资源。
- POST /api/pair 凭一次性码配对。GET /api/state（支持 session_id 或 window_id 选会话）、/api/projects、/api/history、/api/events 读取快照、项目列表、历史、事件流。历史接口支持 project、q 和 offset 参数。GET /api/messages 接受 window_id、session_id 和 before，按消息位置向前分页。POST /api/send、/api/interrupt、/api/session/new、/api/session/select、/api/permission、/api/question 和 /api/unpair 执行对应动作。GET /api/models 按窗口和会话列出可选服务商与模型；POST /api/model 提交 window_id、session_id、provider 和 model 并应用到指定窗口。客户端通过 Authorization Bearer 请求头鉴权；旧客户端的 token 查询参数仅在事件流入口兼容。
- 新建会话同时传当前 window_id 和 session_id。历史切换传目标 session_id。授权/提问额外携带当前请求的 call_id，过期操作返回具体错误。
- 带附件的消息通过已鉴权的 POST /api/send-files 提交 window_id、session_id、text 和 files（每项为 name 与 Base64 编码的 data）。插件将文件保存到自身数据目录的 uploads 子目录，再通过能力池 session.send 交给指定会话。宿主拒收时清理该批文件；已接收的文件保留供会话再次读取，需要释放空间时可在电脑上删除已不用的附件。
- 回归测试命令为 `python -m pytest -q tests/test_mobile_remote.py`。

本机 HanaAgent 1.5.118-beta 的移动端为独立 PWA，服务端提供局域网移动二维码和设备配对。它的公网中继由已登录的账号申请 relay ticket 后建立 WebSocket。DriFox 沿用自己的设备鉴权，并让临时或自管 HTTPS 隧道承载手机访问。

## 许可证

GPL-3.0-or-later
