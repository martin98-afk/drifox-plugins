---
description: 把素材排成可离线阅读的单文件网页文章
type: prompt
parameters:
  - name: "--layout="
    description: "排版方式（长文、访谈、图解）"
    param_type: value
    required: false
    value_options: ["长文", "访谈", "图解"]
  - name: "<input>"
    description: "文稿、文件、网页或截图"
    param_type: positional
    required: false
---

# 把素材排成可离线阅读的单文件网页文章

从用户参数、附件和本轮上下文提取文稿、文件、网页或截图。缺少必要信息时只问阻塞执行的一项，给出示例 `/article-page --layout=访谈 访谈.md，保留说话人和原话`，不要把示例当作输入。

`--layout=` 可选长文、访谈、图解，未指定时按任务意图判断。用 `skill` 加载 `beautiful-article-skills:beautiful-article`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

长文按论点分节，访谈保持发言顺序和署名，图解让图例紧邻说明。先提取标题、引文和图表，来源无法访问时请用户粘贴正文，避免凭标题写作。

离线打开生成的 HTML，检查手机宽度下的长链接、图片和表格；外链资源失效时内嵌可用素材或明确缺项，逐字核对引文。
