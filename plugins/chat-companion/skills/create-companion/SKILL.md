---
name: create-companion
description: 为 DriFox 智能伙伴创建或修改可播放的透明桌宠图集，制作可在角色选择器中发现的 Codex 兼容 pet.json；也可从 Petdex 平台搜索并安装现成的桌宠。
---

先用用户给出的名字、角色外观和参考图确定一张待机关键帧。用户只指定主题时，可以自行设计轮廓和配色。保持角色在每一格的比例、脚底基线和朝向一致，再制作动作关键帧。源素材可用用户提供的透明帧、绘图工具或程序绘制的原创像素图。交付实际图集与清单，并从磁盘重新打开验证。

## 图集

每格 192 × 208 像素，每行 8 格，从左到右播放。从第一行往下排布如下。未用格保持透明。

| 行 | 动作 | 有效帧数 |
|---|---|---|
| 1 | 待机呼吸或眨眼 | 6 |
| 2、3 | 向右跑、向左跑 | 各 8 |
| 4 | 挥手 | 4 |
| 5 | 跳跃 | 5 |
| 6 | 失败 | 8 |
| 7 | 等待输入 | 6 |
| 8 | 工作 | 6 |
| 9 | 检查 | 6 |

基础版为 1536 × 1872，清单版本填 1。要跟随鼠标，用版本 2 的 1536 × 2288 图集。第 10、11 行共 16 帧依次朝向正上方开始顺时针每隔 22.5° 的方向。注视帧要保留完整身体，鼠标靠近时播放器会直接显示该格。

## 找现成桌宠

用户只想换一只、或没有自己的角色设定时，先搜 [Petdex](https://petdex.dev) 再考虑从零画。五千多只，全部遵循上面同一套 Codex 图集契约。

- 全量清单：`GET https://petdex.dev/api/manifest`，一次约 2 MB，字段有 `slug`、`displayName`、`spritesheetUrl`、`petJsonUrl`、`zipUrl`、`spriteVersionNumber`。本地筛选最稳，别给它加查询参数，会 403。
- 关键词搜索：`GET https://petdex.dev/api/pets/search?q=<关键词>`，返回 `pets`（含 `description`、`tags`、`vibes`、`featured`、`spritesheetPath`、`spriteVersionNumber`）、`total` 和 `nextCursor`。每页 60 条，翻页把游标带上。
- 挑热门：认 `featured: true` 的官方精选；同名字有多个版本时选 `spriteVersionNumber` 与实际图集一致的那条。
- 安装到 DriFox：把 `spritesheetPath` 下载成 `~/.drifox/pets/<slug>/spritesheet.webp`，同目录写 `pet.json`，`displayName` 和 `spriteVersionNumber` 照抄返回结果，`spritesheetPath` 填本地文件名。也可以 `npx petdex install <slug>` 装进 `~/.codex/pets/`，DriFox 角色库会一并读到。
- 下载完仍按上表核对尺寸、行数和每行有效帧数。帧数不足的图集会卡在空帧，不要拿来当现成宠物用。
- 版权：Petdex 是社区投稿，同人角色和商业 IP 占很大比例。个人本地使用可以；要随插件或仓库分发，只挑原创且作者明确许可的，并保留作者署名。

## 交付与验证

在用户指定目录创建独立的角色子目录。希望能从 DriFox 刷新发现时，默认使用 `~/.drifox/pets/<角色名>/`，已有同名角色时用新目录。若用户明确要在 Codex 中共用，可以使用其 `CODEX_HOME/pets/`（默认 `~/.codex/pets/`）。DriFox 也能从任意位置导入清单。

将透明 RGBA 图集保存为 PNG 或无损 WebP，并同目录写入 UTF-8 的 `pet.json`。例如带注视动作的角色使用：

```json
{
  "displayName": "萤灯",
  "description": "在工作时点亮尾灯的小萤火虫",
  "spriteVersionNumber": 2,
  "spritesheetPath": "spritesheet.webp"
}
```

从清单相对路径重新加载图像。核对版本、尺寸、透明背景，以及每个有效格都能看到角色。预览待机、左右跑和注视帧，检查裁切、边缘杂色、脚底漂移和左右颠倒。若只拿到静态参考图，应补齐动作再作为动画交付。最后提供两个文件的位置，并说明「设置 → 插件 → 智能伙伴 → 配置 → 刷新」，点击角色即可使用。目录在角色库以外时，使用「导入」选中清单。
