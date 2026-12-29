# 一镜到底动效片（onetake）

做产品发布片、预告片、功能演示与 UI reel：每一个画面都从上一个画面里长出来，是一整条连续的镜头，不是一张张轮流出场的 PPT。迁移自 [feitangyuan/onetake](https://github.com/feitangyuan/onetake)（v2.0，PolyForm Noncommercial 1.0.0）。

## DriFox 快速命令

`/motion-take --task=诊断 ./promo，找出转场看起来像换页的原因`

把片段连成一个镜头或找出动效的断点。输入 `--task=` 可选诊断、草稿、终版，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## 它补的是什么

本仓已有的视频技能各管一段：`hyperframes` / `remotion` 管「怎么渲」，`video-shotcraft` 管镜头配方，`huashu-art-motion` 管导演方法论与门禁。onetake 补的是**画面之间的承接**——把两个镜头的交接处当设计重点，并且**用数字验收**。

| 能力 | 具体是什么 |
|---|---|
| 承接（carry） | 每个段落边界必须有一个东西活下来并可见地变成下一拍：容器变场景、舞台从主体打开、镜头穿过卡片、角色收拢成标志 |
| 节奏（rhythm） | 镜头长度差 ≥ 4 倍、至少一段近乎静止；等长镜头一律读作幻灯片 |
| 验收 oracle | `scripts/verify_promo.py`：节奏、承接分（< 0.5 判 FAIL）、曲线（> 80 px/帧 无快门模糊判 FAIL）、构图（`__meta.inFrame` 出框判 FAIL） |
| 参考片拆解 | `scripts/analyze_ref.py`：能量图、剪切点、静止占比、接触表、运动线（t80 / smear） |
| 44 个动作库 | `lib/motion.js` → `window.OM`：入场、承接、接触、实时光场、相机与投影、流体、热力；每个都是时间的纯函数 |
| 7 套 look | `looks/looks.json`，每套八个色 + 三款 OFL 字体，`scripts/look.py apply` 子集化内联成 `look.js`，`file://` 下也有真字体 |
| 逐帧渲染 | `scripts/render.py`：1080p30 草稿 / 4K60 终版，真实快门运动模糊（多帧线性光积分，静止帧自动跳过），多进程并行 |
| UI 重建 | `lib/ui_kit.js` → `window.UIK`：截图还原界面、DOM 量高亮、可读性校验、`?lang=` 多语言时间扭曲 |
| 声音 | 一首歌推进全片，动作声用实录素材；`scripts/music_map.py` 出 BPM/小节/掉拍/调性 |

## 安装与依赖

插件装好后技能在 `<插件目录>/skills/onetake`。运行需要：

```bash
pip install playwright numpy scipy Pillow matplotlib opencv-python fonttools brotli
python -m playwright install chromium
```

另需 `ffmpeg` / `ffprobe` 与 `node` 在 PATH。配音额外要 `faster-whisper` 与 Kokoro（`kokoro-onnx`、`soundfile`），按 `scripts/vo_tools.py` 的说明单独建 venv。

## 用法

- 「给我的 App 做个 15 秒发布视频」
- 「按这几张截图复刻界面做功能演示，不录屏」
- 「我的动效视频像 PPT，帮我改」
- 「把这条参考片的节奏拆成数字，再按它做一条」

## 与上游的差异

- **平台适配**：文档里 `python3 scripts/xxx.py` → `python <SKILL_DIR>/scripts/xxx.py`（`SKILL_DIR` 为技能目录，安装位置不固定）；GPU 参数由硬编码 `--use-angle=metal` 改为按平台取 `metal` / `d3d11` / `vulkan`；`file://` 拼接改用 `Path.as_uri()`（Windows 盘符与中文路径不再拼错）；`render.py` 的可用内存探测补了 Windows（`GlobalMemoryStatusEx`）与 Linux（`/proc/meminfo`）；SKILL.md 补了 PowerShell 的建目录/拷贝与停止渲染进程写法。
- **裁剪**：`cases/*/*.mp4` 与 `assets/**/*.gif`（约 220MB 成片与预览图）未收，`cases/*/README.md` 的拆解文档全部保留；`references/real-takes.md`、`scripts/music_id.py` 是 Pro 版内容，上游公开仓也没有。
- **未改**：方法论正文、`lib/`、`looks/`、`gallery/`、`templates/` 与其余脚本逻辑。

## 授权

PolyForm Noncommercial 1.0.0：个人、教育、研究等非商业用途免费，**商业使用需 [onetake Pro](https://onetakemotion.com)**。完整条款见 `LICENSE`。
