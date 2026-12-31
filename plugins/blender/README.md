# Blender 建模

在 DriFox 的插件市场安装并启用「Blender 建模」，选一个支持工具调用的对话模型，就可以直接描述作品。已有 DriFox 模型配置可以复用，插件不保存模型密钥。能读图的模型还可以看渲染图再改。普通建模全程在本机后台运行，无需打开 Blender、安装 addon 或启动 MCP。

## 第一个作品

在有写入权限的项目中发一条消息。也可以点斜杠命令 `/blender`。

```text
/blender 做一张北欧风圆茶几，胡桃木色桌面直径 80 厘米、厚 4 厘米，
四条哑黑金属腿，总高 45 厘米。给我工程、GLB 和一张预览。
```

第一次使用，插件会先查找本机 Blender。没有安装或版本低于 4.2 时，让助手调用 `blender_prepare`。经工具授权后，它会验证本机安装，自动查找时跳过已验证过旧的程序。没有合适版本时从 [Blender 官方发布目录](https://download.blender.org/release/Blender4.5/) 下载 4.5.18 LTS 便携版（数百 MB），按[官方 SHA-256](https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256) 校验，解包并启动 `bpy` 自检。请预留至少 3 GiB。无需管理员权限。模型和 Blender 程序都不随插件安装包分发。

成功后，预览和文件会进入消息成果栏。接着可以对同一模型提出修改。

```text
保持桌腿不变，把桌面换成墨绿色，边缘加 3 毫米倒角，再给我正面、右侧和俯视图。
```

每次生成一个新目录，默认位于当前工作目录下的 `Blender/<作品名>-<随机后缀>/`。同名任务可以并发运行。助手可将上一版工程作为 `source` 续改，也能读入你自己的文件。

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

## 环境和排错

| 情况 | 处理 |
| --- | --- |
| 未找到 Blender 或版本过旧 | `blender_doctor(mode="background")` 只检查路径。`blender_prepare` 会启动程序验证 `bpy`，自动跳过已确认低于 4.2 的安装。无法启动时请检查兼容性或指定其他程序 |
| 装在自定义位置 | 给工具传 `blender_path` 或设置 `BLENDER_EXE`。可传 macOS 的 Blender.app。优先级依次为显式路径、环境变量、PATH、常见安装目录、插件便携版。指定的路径无效时不会换到别处 |
| 自动下载失败 | 检查网络、校验信息及可用空间。也可以从 [Blender 官网](https://www.blender.org/download/) 安装后指定路径。后台模式要求 Blender 4.2 或以上 |
| 程序位置和卸载 | 便携版在当前 DriFox 数据目录的 `plugin_data/blender/blender-4.5.18/`。macOS 支持 Intel 和 Apple 芯片，Windows 支持 x64 和 ARM64，Linux 支持 x64。关闭相关 Blender 进程后可以移除该便携版目录。用户作品在独立目录 |
| 提示端口未连通 | 仅实时编辑需要端口。普通建模直接使用 `blender_build`、`blender_assemble` 或 `blender_loft` |
| 超时或内存紧张 | 减少细分、预览张数、分辨率和采样，必要时先保存工程再出图。会话取消时插件会停止本次后台 Blender |
| 画面与尺寸不符 | 核对单位、部件范围、隐藏状态和视图层。若需要保留特定构图，在工程设置相机并指定 `views=["scene"]` |

## 可选的实时编辑

只有要操作**当前打开的 Blender 窗口**时才需要此模式。先保存手头工作，在可信设备上调用 `blender_setup` 安装随包 addon 并启用。打开或重启对应 Blender，执行 `blender_doctor(mode="live")` 检查 TCP、addon 和 `bpy`。使用 `blender_scene` 查场景或物体，`blender_run` 修改当前场景，再用 `blender_view` 看视口截图。实时模式不预置 `df`。

`.mcp.json` 的 `blender` 服务从 1.1.0 起默认关闭。需要上游额外的资产库等工具时，在 DriFox 的 MCP 管理页手动启用。首次使用 `uvx` 会联网拉取 `mcp-for-blender`。可安装 `python-runtime` 插件提供 `uvx`。

## 授权与隐私

- 后台进程和实时连接都以本机当前用户权限运行。`blender_build` 和 `blender_run` 能执行任意 Python，独立进程没有沙箱隔离。授权前请核对代码和文件路径。安装、装配、放样、建模和实时执行都注册为危险工具。工具的自动另存策略无法约束脚本自己执行的写入或删除。
- 后台建模不需要监听端口。实时 addon 默认在本机回环地址的 9876 端口启动无鉴权的 Python 服务，本机其他进程也能调用它。不要对外开放或转发。不用时可在 Blender 偏好设置中停用 addon。改端口后要同步设置 `BLENDER_PORT`。
- 本机生成的内容摘要、路径、预览和脚本输出会随对话交给所选模型。处理保密设计时请确认模型和数据处理方式。

## 开发验证

将 `PYTHONPATH` 指向 DriFox 主仓库，使用宿主开发虚拟环境的 Python。设置 `BLENDER_TEST_EXE` 为真实程序或 .app 路径后，从插件仓库根目录运行 `python -m pytest -q tests/test_blender.py tests/test_tool_experience.py -k blender`。不设置时跳过真实 Blender 用例，测试不会自动下载程序。真实测试使用独立临时工作目录。

## 许可

本插件自有代码采用 MIT。随包的 [addon](addon/blender_mcp_addon.py) 来自 [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender)，许可见 [NOTICE](addon/NOTICE.md) 和 [LICENSE](LICENSE)。官方 Blender 程序由用户按需直接从官方获取，遵循 [Blender 许可](https://www.blender.org/about/license/)。
