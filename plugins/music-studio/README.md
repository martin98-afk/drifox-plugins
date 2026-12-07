# 音乐工作室（music-studio）

工作台内的现代音乐播放器：在线搜索、专辑详情、歌词定位、歌单与喜欢、热门榜单与播客，编码时挂着听。

## 入口

| 操作 | 效果 |
|------|------|
| 侧栏「插件扩展」→ 音乐工作室 | 在工作台打开播放器页签 |
| `/music-studio` | 同上 |
| 关闭页签 | 默认继续播放（后台播放开启），重开页签瞬时恢复；关闭后台播放则停播并销毁 WebEngine |

页签首次显示时才创建 WebEngine 与播放器，工作台预挂载阶段只建骨架。卡片实例由宿主按 `window_id + card_id` 缓存，关页签只摘 tab 不销毁实例。

## 功能

| 视图 | 内容 |
|------|------|
| 发现 | 欢迎卡片、热门榜单、专辑精选、推荐歌单、热门播客 |
| 搜索 | 单曲 / 歌手 / 专辑 / 歌单 / 播客，专辑可打开详情并播放整张；最近搜索存本地，跨会话保留 |
| 歌词 | 逐句高亮跟随，点歌词行跳转到对应位置；背景用封面虚化 |
| 我的 | 本地歌单（新建 / 改名 / 删除 / 增删曲目）与我喜欢的音乐 |
| 播放条 | 顺序 / 列表循环 / 单曲循环 / 随机、上一首下一首、播放队列、音量与静音 |
| 低干扰模式 | 隐藏封面与悬停动效，只留文字与播放控件 |

播放由宿主 `QMediaPlayer` 输出（WebEngine 的 HTML5 Audio 在打包宿主里实测无声），WebEngine 只负责界面。

## 音源

顶栏可随时切换音源，各音源能力不同：

| 音源 | 播放 | 说明 |
|------|------|------|
| Meting 聚合 | ✓ | 经公共节点取网易云音源，正版热门曲目可播率最高 |
| 网易云音乐 | ✓ | 元数据与歌词最全；播放走 Meting 节点（部分曲目为试听版）。登录后可读账号歌单与「我喜欢的音乐」 |
| B 站 | ✓ | 搜视频抽音轨，翻唱 / 合集可播 |
| QQ 音乐 | ✗ | 仅浏览搜索与榜单，播放需登录凭证 |
| Audius | ✓ | 免版权电子乐，全部可播 |
| Internet Archive | ✓ | 公共领域音频，全部可播 |

网易云播放优先使用 Meting 公共节点并将 302 解析为最终音频地址，节点不可用时切回网易云官方外链。Meting 依赖第三方公共节点（`met.liiiu.cn`、`api.qijieya.cn`、`api.amarea.cn`）。

## 快捷键

焦点不在输入框时生效，只处理无修饰键，不抢宿主快捷键：

| 按键 | 效果 |
|------|------|
| `Space` | 播放 / 暂停 |
| `←` / `→` | 后退 / 前进 5 秒 |
| `Shift+←` / `Shift+→` | 上一首 / 下一首 |
| `↑` / `↓` | 音量 ±5% |
| `M` | 静音切换 |
| `L` | 歌词视图切换 |

## 设置项

| 键 | 默认 | 说明 |
|----|------|------|
| `default_provider` | `netease` | 默认音源 |
| `search_limit` | `30` | 搜索结果条数（10–100） |
| `precheck_playable` | 关 | 默认点击播放时才探测，避免搜索结果加载阶段请求几十个音源；开启后会预先标注不可播曲目 |
| `precheck_workers` | `8` | 预检并发线程数（1–16），过高可能触发平台限流 |
| `volume` | `70` | 默认音量 |
| `background_play` | 开 | 关页签 / 切走后是否继续播放。开启时保留 WebEngine 与音频，重开瞬时恢复且队列、搜索、滚动位置都在；关闭则关页签即停播并释放资源 |
| `netease_cookie` | 空 | 登录 Cookie，提升部分曲目可播性；留空走匿名外链 |

## 网易云登录
「我的」页侧栏底部「登录网易云」→ 用网易云音乐 App 扫码 → 手机确认。
登录后可读取账号全部歌单与「我喜欢的音乐」，支持一键播放或存成本地歌单。
- 登录态存 `<插件数据目录>/plugin_data/music-studio/auth.json`，与手动填写的 `netease_cookie` 等价，登录态优先。
- 二维码在本地生成（`music_studio_core/qrcode_min.py`），登录链接不经过第三方图片服务。
- 两种登录方式：
  - **网页登录（推荐）**：宿主弹出内嵌网易云登录页，登录后自动读 Cookie。走完整浏览器环境，能过人机验证。
  - **扫码登录**：`/api/login/qrcode/unikey` → `/api/login/qrcode/client/login` 轮询（801 等待 / 802 待确认 / 803 成功）。部分账号确认后会返回 `8821`「需要行为验证码验证」——纯 API 请求没有浏览器行为特征会被风控拦，此时改用网页登录。

## 数据与权限

- 歌单、喜欢、播放状态、音源选择存 `<插件数据目录>/plugin_data/music-studio/library.json`，每次变更原子写盘。
- 封面 HTTP 缓存与搜索历史存 `<插件数据目录>/plugin_data/music-studio/webengine/`（固定名 profile，跨会话复用）。
- B 站音频经本地 `127.0.0.1` 流代理转发：B 站 CDN 返回 `application/octet-stream`，macOS 的 AVFoundation 按 MIME 判容器会直接判为不可播，代理改写成 `audio/mp4` 后正常播放。代理只放行 B 站 CDN 域名，透传 Range，随插件生命周期启停。
- 能力：`plugin.config.read`、`storage.data_dir`、`window.workbench`。
- 联网域名：`music.163.com`（扫码登录与账号数据）、`y.qq.com`、`c.y.qq.com`、`y.gtimg.cn`、`api.bilibili.com`、`www.bilibili.com`、`discoveryprovider.audius.co`、`archive.org`，以及上面三个 Meting 公共节点。

## 开发

不依赖宿主即可跑卡片截图（连拍四档宽度验证布局）：

```bash
python tests/preview.py --width 420 --shot /tmp/music-studio.png --wait 6
```