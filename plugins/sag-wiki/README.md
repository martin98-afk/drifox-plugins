# SAG 本地知识库（sag-wiki）

把本地文档变成可检索知识库。检索运行时**随插件分发**，不用另装 SAG Wiki 桌面端、不用 API Key、不联网。

底层是 [SAG2](https://arxiv.org/abs/2610.22588)（Zleap AI）：单个 SQLite + BM25 词法索引 + jieba 分词，不建向量库、不做 Embedding、建库不调模型。

检索使用当前项目工作目录，`paths` 可以传一个目录或多个目录，重复路径会合并。索引列表读取错误会返回真实原因。添加目录超时后按完整路径核对，避免把同名目录当成成功。

## 装完就能用

1. 装插件（市场里搜「SAG 本地知识库」）
2. 让 AI「把这个目录加进知识库：`D:\我的资料`」
3. 之后直接问「我的资料里 XX 怎么写的」

索引会自动监听文件变更并增量更新，不用手动重建。

## 四个工具

| 工具 | 用途 |
|---|---|
| `sag_search` | 按关键词或问句检索，返回原文 + 文件路径 + 章节 + 行号 |
| `sag_grep` | 固定字符串精确匹配（编号、函数名、报错原文），不做分词 |
| `sag_add` | 把目录或文件加入知识库并建索引 |
| `sag_list` | 查看已索引目录、状态与文件数 |

## 两种检索模式

| mode | 行为 | 依赖 |
|---|---|---|
| `fast`（默认） | 本地 FTS5 词法检索，BM25 排序 | 零依赖，离线可用 |
| `deep` | JEV 决策模型做多跳语义召回 | 需另行配置 JEV 服务（TypeSafe AI 托管 API） |

`deep` 那半不是本地能实现的：JEV 是托管 API，权重不公开，SAG Wiki 自己也每次请求打远端。插件默认走 `fast`，需要多跳语义检索的用户自行 `sag config` 配置。

## 支持的文件

Markdown、纯文本、代码、PDF、Word/Excel/PPT、EPUB、CHM、RTF、HTML、图片（系统 OCR）、音视频（需额外组件）。

PDF 解析依赖随包的 pdfium，长 PDF 拆分依赖 qpdf，两者都在 `deps/<platform>/` 里，不需要系统安装。

## 体积与平台

| 平台 | 产物 |
|---|---|
| Windows | `deps/win32/`：sag.exe + pdfium/ + qpdf/ |
| Linux | `deps/linux/` |
| macOS | `deps/darwin/` |

二进制不进仓库，由 `opsprep/build_sag.py` 在 CI 的对应平台 runner 上构建（`deps.prepare` 通道）。本地自测：

```bash
python plugins/sag-wiki/opsprep/build_sag.py --platform win32 --dest plugins/sag-wiki/deps/win32
python plugins/sag-wiki/opsprep/build_sag.py --platform win32 --dest plugins/sag-wiki/deps/win32 --check
```

构建脚本固定源码 commit 与 pdfium/qpdf 版本 + sha256，保证可复现。

## 排障

| 现象 | 原因与处理 |
|---|---|
| 「内置 SAG 运行时缺失」 | 该平台产物没生成。重装插件，或联系作者补构建 |
| 「JEV 未配置」 | deep 模式需要外部服务，改用 fast |
| 搜不到但文件确实在 | 该目录还没 `sag_add`，或索引未完成（`sag_list` 看 status） |
| 首次索引很慢 | 大目录首次建库需要时间，之后增量更新 |

## 许可

插件本体 MIT。SAG Wiki / SAG2 由 [Zleap](https://www.zleap.com/) 开发，MIT 许可，本插件按许可随包分发其编译产物。
