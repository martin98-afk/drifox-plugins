# ollama

Ollama 服务商插件，将本地推理模型接入 DriFox。数据（icon / API URL / 默认参数 / 模型列表 / family 能力）全部由本插件声明。

## 使用提示

此服务商的健康状态由宿主查询模型目录得出。目录可用只表示能读取型号，调用权限与用量需按实际请求结果确认。

点击「获取模型列表」读取当前服务的 /v1/models，保留完整版本标签和视觉对话模型。没有模型时请先在 Ollama 下载。地址预设可在 localhost 与 127.0.0.1 之间切换，本机模型查询绕过系统代理。

## 组件

- `providers/ollama.py` — 注册 `Ollama` 服务商定义（默认 `http://localhost:11434/v1`）。

## 使用

安装后，模型选择器即可选用 Ollama 本地模型（llama3 / qwen2.5 / mistral 等），无需修改 DriFox 运行时。
