# 亿模亿样（yimoyiyang）

右侧工作台里的「亿模亿样 · ArenaGalleri」浏览页：同一份提示词交给各家模型生成的作品与效果对比。

## 功能

- **题库**：330 道题（搜索题目/提示词/标签，按分类 + 领域两级筛选，领域按 4 个分组列出），显示作品数、分类与标签；收藏（★ 收藏）
- **题面详情**：提示词与变体（默认/长/短）切换、展开全文、参考资料
  - 「写入输入框」：把当前提示词写入 DriFox 对话输入框（`input.write`）
  - 「复制」：复制提示词到剪贴板
  - 本题榜名次（作品行 `#n`）、盲评池规模（`activity.arena`）、盲评代表作 / 本题封面标记（`activity.featured`）
- **模型作品**：该题下各模型的作品列表（截图缩略图、模型名、档位、厂商、工具）
- **作品详情抽屉**：大截图（首屏 / 移动端 / 模型预览图等）、模型信息、简介
  - 「在线预览」：系统浏览器打开可交互的线上作品（3D 场景在浏览器里才跑得动）
  - 「官网查看」：打开亿模亿样官网对应条目
  - 「写入输入框 / 复制」：复用该作品所用提示词
- **作品**：全站 7000+ 作品分页浏览，按「官方 / 非官方」筛选、搜索模型/厂商/题目
- **榜单**：总榜 / 分类榜 / 领域榜（`leaderboard?domain=`），按配置或按模型（`by=model`）、来源筛选（官方 / 非官方），行内显示评分区间 `±`；点一行跳到该模型的作品列表

## 数据来源

- 目录：`https://api.arenaofbias.icu/api/catalog`
- 榜单：`https://api.arenaofbias.icu/api/leaderboard`（`category` / `domain` / `task` / `by` / `provider` 参数）
- 盲评池与代表作：`https://api.arenaofbias.icu/api/activity`（只取 `arena` / `featured`）
- 截图：`https://media.arenaofbias.icu/media/...`

全部公开只读接口，不需要登录；站点账号功能（盲评投票、投稿、发起题目）不在本插件范围内。

## 能力声明

```json
"capabilities": ["net.http", "input.write", "storage.data_dir"]
```

## 加载与缓存

- 目录接口约 1.5MB（gzip），首次下载需数秒；抓完写 `<app_data>/plugin_data/yimoyiyang/catalog.json.gz`
- 下次打开先读磁盘缓存秒开（~0.1s），后台联网校验 `catalogDigest`，变了才重建并推送，没变不打扰界面
- 同一进程内目录索引走模块级 `_SHARED` 共享；刷新按钮加载中旋转（同插件市场）
- 榜单按参数组合（task/category/domain/by/provider）缓存在页面实例内；`activity`（盲评池/代表作）按需后台抓一次并跨页面实例共享

## 模块

- `ui/__init__.py`：`register_ui` 注册右侧工作台页（page_id = `yimoyiyang`，联动命令 `/yimoyiyang`）
- `ui/page.py`：`YimoyiyangPage(WebUIPage)` —— 后台线程抓目录/榜单/activity + RPC（state/ui_state/questions/question/works/work/board/activity/use_prompt/copy_prompt/open_url）
- `ui/data.py`：纯 Python 数据层（目录归一化、检索、分页、榜单整形）
- `ui/view.js` / `ui/view.css`：Web 界面（题库 / 题面详情 / 作品 / 榜单 / 作品抽屉）
- `ui/webui/`：WebUIPage 资源包（CSP 放行 `img-src https:` 以显示站点截图）
- `tests/test_data.py`：数据层单测

## 开发备注

- 工作台页的宿主宽度默认 480px（可拖到 320–820），界面按这个宽度设计；
- 页面 view 在切换到别页 8 秒后销毁，切回重建时 `build()` 会重新推送目录状态，前端重新拉数据；界面位置（页签/题面/搜索/筛选/分页）经 `ui_state` RPC 存在页面 Python 实例内，`boot()` 时自动恢复；
- 3D 小模型（`previewModel` / `.sbox`）需要 three.js 渲染，插件里用「截图 + 浏览器打开在线场景」替代。
- 插件图标取自亿模亿样官网 `/assets/logo.svg`（原样，仅加 64px 尺寸）。

## 操作提示

题库、作品和榜单会分别保留搜索词。返回题库时会恢复先前的筛选，点「清除筛选」即可清空题库搜索词、分类、领域和仅收藏条件。切换页面后，上一页延迟返回的请求不再打断当前浏览。

收藏、复制与写入等反馈显示在发起操作的题库页或作品抽屉内。切页或关闭抽屉后，延迟返回的结果不会在新页面弹出。
