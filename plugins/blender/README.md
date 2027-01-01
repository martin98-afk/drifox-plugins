# Blender 建模

在 DriFox 的插件市场安装并启用「Blender 建模」，选一个支持工具调用的对话模型，就可以直接描述作品。已有 DriFox 模型配置可以复用，插件不保存模型密钥。能读图的模型还可以看渲染图再改。普通建模全程在本机后台运行，无需打开 Blender、安装 addon 或启动 MCP。

## 第一个作品

安装完成后关闭社区市场，在有写入权限的项目中**新建对话**，直接描述作品或使用斜杠命令 `/blender`。原对话可以保留，不用清空历史、重置缓存或重启 DriFox。

```text
/blender 做一张北欧风圆茶几，胡桃木色桌面直径 80 厘米、厚 4 厘米，
四条哑黑金属腿，总高 45 厘米。给我工程、GLB 和一张预览。
```

插件小包不包含 Blender 程序或模型权重。首次建模先检查已有程序，包括常见安装位置、用户目录里的便携版和插件数据目录里的旧安装。安装插件、检查程序、建模和导出都不会自动下载引擎。可用版本为 Blender 4.2 或以上。

缺少可用程序时，`blender_prepare` 会先逐个验证本机程序，再通过 DriFox 提问卡询问。**只有本次明确选择「下载并安装」才会下载**。首项为「暂不下载」。普通工具授权、跳过、取消、超时、AI 代答或会话没有提问能力都不会放行。也可以自行安装，再提供程序路径。

确认后从 [Blender 官方发布目录](https://download.blender.org/release/Blender4.5/) 获取 4.5.18 LTS 便携版（数百 MB），按[官方 SHA-256](https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256) 校验，解包并启动 `bpy` 自检。需预留至少 3 GiB，无需管理员权限。

成功后，预览和文件会进入消息成果栏。接着可以对同一模型提出修改。

```text
保持桌腿不变，把桌面换成墨绿色，边缘加 3 毫米倒角，再给我正面、右侧和俯视图。
```

每次生成一个新目录，默认位于当前工作目录下的 `Blender/<作品名>-<随机后缀>/`。同名任务可以并发运行。助手可将上一版工程作为 `source` 续改，也能读入你自己的文件。

主会话里，插件通过 `PreUserMessage` 识别建模或实时编辑请求，引导模型用 `tool_search` 查工具、用 `tool_execute` 调用。没有匹配到时可直接用 `/blender`。有些模型会用终端列出项目文件。建模请求中的 `PreToolUse` 会拦截常见的 Bash 下载、安装 Blender 或 bpy、拉起第三方 Blender MCP、直接运行建模脚本以及用脚本解析 `report.json` 的命令。用户明确要求命令行运行脚本时保留该工作方式。此检查依赖宿主启用插件钩子和当前请求文本，无法拦截任意程序或脚本的所有行为。

| 成果 | 用途 |
| --- | --- |
| `作品名.blend` | 保留场景和可编辑对象，建议以此文件继续修改 |
| `iso.png` 等 | 用于检查的 Cycles CPU 渲染图。默认摄影棚和阴影地面只出现在预览，不写入工程 |
| `作品名.glb`、`.stl`、`.obj` + `.mtl`、`.fbx` | 按请求另行导出。OBJ 需保留材质描述文件和同目录的 `texture-*` 贴图，外部贴图可能仍需原资源 |
| `report.json` | 各部件的世界包围盒、材质、顶点、面、三角面和网格检查结果 |
| `model.py` | 本次创建或修改的代码。通过本插件的 `blender_build` 运行可使用预置 `df` 函数。增量代码需要相同的 `source` |

## 让助手做什么

- **按尺寸装配**。用 `blender_assemble` 自动从下到上叠放盒子、柱体、锥体、球和圆环。同层可以圆周阵列。用 `unit` 选择 mm、cm 或 m。`total_height` 指定总高时可以留一层高度不填，插件自动反推。高度不符时返回各层修改建议。以底面中心为原点，居中就省略 x、y、z。x、y 表示整层的偏移，z 只校验本层底面的高度。默认额外交付 GLB，传 `formats=[]` 可关闭。示例见[建模技能](skills/blender-modeling/SKILL.md)。
- **加工孔位**。矩形板或圆柱可用 `holes` 在顶面垂直钻孔。每个孔填直径 `diameter` 和相对本件中心的 x、y，默认贯通。盲孔加 `blind_depth`，从顶面向下计。矩形四角等距孔只填一组 `diameter` 和 `corner_inset`，后者是孔心到相邻两边的距离。所有尺寸跟随 `unit`，每件最多 64 孔，部件和切削体合计最多 512 个。可直接要求“长 100、宽 60、厚 8 毫米的铝板，四角各打直径 6 毫米的通孔，孔心距相邻边 10 毫米，出 STL 和俯视图”。
- **按截面放样**。用 `blender_loft` 创建连续外形。指定成品总高 `total_height` 和最大截面外径 `max_diameter`，按从底到顶的顺序列出 `sections`。每个截面填高度 `z` 与外直径 `diameter`，也可加特征名 `name`、椭圆全深 `depth` 和中心偏移量 `x`、`y`。工具按两个成品尺寸缩放轮廓，平滑插值，`smooth=false` 改为直线连接。偏心量使用原单位，偏心造型的整体外包宽度可能超过最大截面直径。默认另交付 GLB。
- **做空心件**。放样时按毫米填写 `wall_mm` 和 `base_mm`，与 `unit` 无关。壁厚为 0 生成实心件。正的壁厚生成开口内壁，默认底厚等于壁厚，底厚填 0 生成贯通管。壁厚指同一水平截面内在两根主轴上的单侧内缩量，斜面法向实际厚度会有差别。可直接要求“做一只高 22 厘米、最大直径 14 厘米的鼓腹青瓷花瓶，束颈、外翻口、壁厚 3 毫米、底厚 5 毫米，出正面和俯视图”。
- **指定材质**。按层装配、截面放样和 `df.material` 都支持 `finish`。胡桃木、橡木、大理石、亚麻和拉丝金属会在本机生成可打包的纹理，也支持光面金属、玻璃、陶瓷釉面和纯色。规则网格自动投影 UV，复杂曲面需检查贴图接缝和拉伸。生成的贴图随工程和 GLB 打包。OBJ 会将直接引用的内嵌 PNG 或 JPEG 写到同目录，FBX 请求嵌入贴图。
- **自由建模**。用 `blender_build` 执行模型写的 Blender Python。源码传 `code` 或 `code_lines` 二选一，后者用字符串数组逐行保留缩进，避免多行代码的换行转义错误。可用 `df.between` 连接空间端点、`df.helix` 做可编辑螺旋、`df.hole` 钻任意方向的圆孔、`df.boolean` 做布尔并集、交集或差集。切削体在工程里隐藏，可从布尔修改器找回。也可以直接调用 Blender API 创建自由网格、骨骼、材质节点或完整场景。组合示例见[造型参考](skills/blender-modeling/references/modeling.md)。
- **修改或转格式**。将 `.blend`、`.glb`、`.gltf`、`.obj`、`.stl` 或 `.fbx` 的路径填进 `source`。只预览或转格式时不用提供代码。读入 .blend 时关闭自动脚本。工具自动另存，渲染或导出中断时会列出已经保存的工程，可直接从它重试。
- **检查和交付**。`views` 默认 `["iso"]`，可选 front、right、top、left、back、bottom 或 scene，最多四张。`side` 等同于 `right`，生成 right.png。`scene` 使用工程已有的相机与灯光，`[]` 跳过渲染。`resolution` 默认 800，`samples` 默认 12，`timeout` 默认 300 秒。`formats` 可选 glb、stl、obj、fbx，.blend 始终生成。STL 按毫米读写，OBJ 按米读写。GLB 使用米，遇到其他场景单位会在导出文件中添加一个统一缩放的根节点。FBX 使用 Blender 的单位转换。

尺寸按当前视图层求值后的几何顶点计算，考虑世界变换、实例和场景单位，不含隐藏渲染的物体、相机和灯光。报告会提示相同包围盒、Z 方向整层空隙、边界边、孤立边、超过两面共边和零面积面。不同格式可能拆点、合并物体或丢失特定修改器、复杂材质和动画。打印前还要检查自交、壁厚、部件连接和切片结果。复杂作品的准确度取决于对话模型以及给出的尺寸与参考图。

### 核对部件有没有接触

若需让两个独立部件相接，可在代码中调用 `df.touch("左鳍", "星星", overlap_mm=0.1)`。它沿采样点间的向量平移第一个物体，保留姿态，不改变第二个物体。可选的额外推进量以毫米计，默认 0。已贴近或相交时保持原位。移动后未检测到接触会恢复原位。移动件不能带子级、动画或约束，仅支持普通物体父级。需要绕铰链旋转、保持骨骼姿态或避开障碍时请用具体的 Blender Python 约束。

对“握住杯子”“抱住星星”等需求，可给 `blender_build` 传 `contacts=[["左鳍","星星"],["右鳍","星星"]]`。按物体的精确名称最多检查 12 对。已有工程可只传 `source`、`contacts` 和 `views=[]`。工具按修改器求值后的世界坐标检查表面，不移动物体。结果在工具回复和 `report.json` 的 `geometry.contacts` 中。若未检出接触，回复会提示如何在下一次调用中用 `df.touch` 调整并复查。

- 表面相交时请核对是否穿插过深。未检出相交时，工具双向取样，给出采样距离上界及由前者指向后者的 XYZ 向量，单位均为毫米。0.001 毫米内标为贴近。相切、共面、包含可能漏检。
- 每个物体最多采用 2048 个顶点做距离采样。检查预算为单件 10 万三角面、20 万顶点，合计 25 万三角面。名称缺失、实例重名或超过预算时明确报告未检查。建模和导出仍可继续。

## 环境和排错

**插件已安装，助手却找不到工具时，先查 DriFox 里的开关。** 打开「能力管理 → 工具 → Blender 建模」，核对工具组及需要的单项，再检查当前会话是否允许调用。有些旧配置会在重装后保留停用选择。普通建模至少需要 `blender_doctor` 和本次建模用到的工具。设置中的 Blender 程序路径仅在工具可用后生效。

对建模请求，`PostToolUse` 只在按名称查找本插件工具且宿主明确返回没有匹配项时，提醒助手先检查上述设置。提示不会读取其他插件的配置、改写工具返回值或自动启用停用项。插件或钩子整体关闭时无法提示。

| 情况 | 处理 |
| --- | --- |
| 未找到 Blender 或版本过旧 | `blender_doctor` 默认只查路径。显式传 `mode="live"` 检查窗口，`mode="auto"` 检查两者。`blender_prepare` 会启动程序验证 `bpy`，自动查找时跳过已确认低于 4.2 的安装 |
| 装在自定义位置 | 在插件设置的「Blender 程序」填写可执行文件路径，macOS 也可填 Blender.app。优先级依次为单次 `blender_path`、环境变量 `BLENDER_EXE`、插件设置、PATH、常见目录（含 `~/blender-app`）、插件便携版。指定的路径无效时不会换到别处 |
| 同意下载后失败 | 检查网络、校验信息及可用空间。也可以从 [Blender 官网](https://www.blender.org/download/) 安装后指定路径 |
| 程序位置和卸载 | 便携版在当前 DriFox 数据目录的 `plugin_data/blender/blender-4.5.18/`。macOS 支持 Intel 和 Apple 芯片，Windows 支持 x64 和 ARM64，Linux 支持 x64。关闭相关 Blender 进程后可以移除该便携版目录。用户作品在独立目录 |
| 提示端口未连通 | 仅实时编辑需要端口。普通建模直接使用 `blender_build`、`blender_assemble` 或 `blender_loft` |
| 超时或内存紧张 | 减少细分、预览张数、分辨率和采样，必要时先保存工程再出图。会话取消时插件会停止本次后台 Blender |
| 画面与尺寸不符 | 核对单位、部件范围、隐藏状态和视图层。若需要保留特定构图，在工程设置相机并指定 `views=["scene"]` |

## 可选的实时编辑

例如发送「看看当前打开的 Blender 窗口，列出企鹅胸前的星星用了什么材质，只读」。操作已打开的窗口或明确点名 MCP 时，模型会先查询 `blender-live`，按需启动。打开附件里的 .blend 并导出文件仍走后台。

1. 实时模式需本机有可用的 Python 3 和随包 addon。在可信设备上确认风险后可用 `blender_setup` 启用 addon。先保存手头工作再打开或重启对应 Blender。窗口连不上时用 `blender_doctor(mode="live")` 核对端口、addon 和场景。
2. 随包的 `blender-live` 只用 Python 标准库，采用本机标准输入输出通信，无需 uvx 和第三方 MCP 包。默认按需启动，首次启动按 DriFox 提示确认。MCP 或服务被禁用时请在能力管理中检查。关闭或拒绝后不会由插件自行恢复。
3. 助手通过 `mcp_manage` 查询连接状态，用 `tool_search` 查工具，先读取实际场景。支持查 addon、读场景、搜索、读取物体详情、截取视口及执行 Python。工具名称以 `mcp__blender-live__` 开头。完成后应释放本轮启动的临时服务，保留原有连接。手动选择原生实时工具时也可用 `blender_scene`、`blender_run` 和 `blender_view`。实时模式只预置 `bpy`。

随包的上游 addon 在 Blender 前台启动时可能检查更新。需要关闭这项检查时，在启动 Blender 前设置环境变量 `BLENDERMCP_NO_UPDATE_CHECK=1`。版本检查不会安装 Blender。

旧的 `blender` 服务提供上游额外资产工具，新装默认关闭。启动命令现在使用 `uvx --offline --no-python-downloads`，需已有 uvx、可用的 Python 3.11 和已缓存的 `mcp-for-blender`。缺少缓存会报错。上游资产服务、在线素材和模型服务可能自行联网，普通建模及本机 MCP 不依赖这些服务。

## 授权与隐私

- 后台建模以 Blender 离线模式运行。后台进程和实时连接都以本机当前用户权限运行。`blender_build`、`blender_run` 和 MCP 的 `execute_blender_code` 能执行任意 Python，没有沙箱隔离。授权前请核对代码和文件路径。离线偏好、自动另存或命令检查无法限制任意 Python 的联网、写入或删除。
- `plugin.config.read` 用于读取本插件的 Blender 程序路径。留空时自动查找。
- 后台建模不需要监听端口。实时 addon 默认在本机回环地址的 9876 端口启动无鉴权的 Python 服务，本机其他进程也能调用它。不要对外开放或转发。不用时可在 Blender 偏好设置中停用 addon。改端口后要同步设置 `BLENDER_PORT`。
- 本机生成的内容摘要、路径、预览和脚本输出会随对话交给所选模型。处理保密设计时请确认模型和数据处理方式。

## 开发验证

将 `PYTHONPATH` 指向 DriFox 主仓库，使用宿主开发虚拟环境的 Python。设置 `BLENDER_TEST_EXE` 为真实程序或 .app 路径后，从插件仓库根目录运行 `python -m pytest -q tests/test_blender.py tests/test_blender_hooks.py tests/test_blender_mcp.py tests/test_tool_experience.py -k blender`。不设置时跳过真实 Blender 用例，测试不会自动下载程序。真实测试使用独立临时工作目录。

## 许可

本插件自有代码采用 MIT。随包的 [addon](addon/blender_mcp_addon.py) 来自 [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender)，许可见 [NOTICE](addon/NOTICE.md) 和 [LICENSE](LICENSE)。官方 Blender 程序由用户按需直接从官方获取，遵循 [Blender 许可](https://www.blender.org/about/license/)。
