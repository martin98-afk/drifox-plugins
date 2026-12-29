# Voice Input - 输入框语音听写

操作提示固定在发起对话的顶部，避开底部输入框。重复操作只显示最新一条，切换到其他对话后不再转发迟到的提示。

输入框工具栏麦克风按钮：点击开始录音，再次点击结束并把识别文字插入输入框光标处（不自动发送，可继续编辑）。

**纯云端双引擎**：硅基流动（免费模型，默认优先）+ MiniMax（按量计费）互为备用。自动模式下首选引擎失败（限流/超时/key 无效）自动转备用，单引擎选项失败即报错。识别带标点，秒级返回。

**平台支持**：Windows（winmm）/ macOS（AVFoundation）。Linux 未实现，已用 `platforms` 声明支持范围，不兼容平台的市场卡片会置灰。

## 测试语音识别

先选配置来源，点「测试连接」。若自定义引擎缺少密钥，焦点会移到需要填写的输入框。自动模式至少填写一项即可。测试期间改动配置会让旧结果失效，等按钮恢复后重新测试。错误提示可选中复制，悬停查看详情。

## 使用

1. 点输入框工具栏的麦克风按钮 → 屏幕右下角弹出录音浮窗（红点脉冲 + 计时）
2. 对麦克风说话（单次最长 60 秒，超时自动结束）
3. 再次点按钮（或点浮窗主体）→ 结束录音并识别
4. 识别文字插入输入框光标处，InfoBar 提示结果
5. 取消：点浮窗「取消」键，丢弃本次录音

### macOS 首次使用（麦克风授权）

首次点麦克风按钮时，系统会弹出麦克风授权弹窗，点「允许」即可。

- 未授权就点按钮：弹窗出现的同时本次录音已经开始，**这一轮录到的可能是静音**，允许后重新点一次即可。
- 误点了「不允许」：到 系统设置 → 隐私与安全性 → 麦克风 勾选 Drifox，然后重开 DriFox。
- 宿主 DriFox 必须在 Info.plist 声明 `NSMicrophoneUsageDescription`（`build.py` 的 `_mac_info_plist` 已内置）。缺这个键时 macOS 不弹窗、直接拒绝，录音全程数字静音。

## 配置（设置 → 语音听写配置）

| 字段 | 类型 | 说明 |
|------|------|------|
| 配置来源 | select | 主程序「服务商设置」里 `capability_type=speech_recognition` 的实例，每个实例再展开到具体模型（「语音识别 · 实例名 · 模型名」）；选中后其端点/Key/模型排识别链首位，不选或失效则只用下面的自填 Key |
| 识别引擎 | select | `auto`（默认，硅基流动优先，失败转 MiniMax）/ `siliconflow`（仅硅基流动）/ `minimax`（仅 MiniMax） |
| 硅基流动 API Key | password | [硅基流动](https://cloud.siliconflow.cn/account/ak) 获取；免费模型不消耗余额 |
| 硅基流动模型 | select | 免费模型下拉：Qwen3-ASR（默认）/ SenseVoice-Small / 星尘 ASR 系列，均为免费档 |
| MiniMax API Key | password | [MiniMax 开放平台](https://platform.minimaxi.com/user-center/basic-information) 获取；¥2.50/小时 |

> 两把 Key 均支持环境变量覆盖（`SILICONFLOW_API_KEY` / `MINIMAX_API_KEY`，优先级高于设置页）。推荐至少配硅基流动 Key（免费）；两把都配才能互为备用。

### 测试连接

卡底的「测试连接」会真发一次识别请求验证凭据（上传 1 秒音调 WAV，非人声，识别文本为空属正常）：

- 按当前引擎发：`auto` 先试硅基流动，失败再试 MiniMax，任一成功即通过
- 结果就地显示在按钮同行（绿=可用并带耗时，红=失败原因），不弹窗
- 401/403 直接提示「API Key 无效或无权限」，404 提示端点/模型不存在，429 提示限流
- 用的是卡里**当前填写值**，改完不用先失焦或保存

## 引擎对比

| 引擎 | 价格 | 中文效果 | 说明 |
|------|------|---------|------|
| 硅基流动 Qwen3-ASR（默认） | 免费 | 好，带标点 | 免费模型；SenseVoiceSmall 免费通道限流严重，不建议 |
| MiniMax asr-1.0 | ¥2.50/小时 | 好，带标点 | 稳定，适合做备用 |

## 工作原理

```
点按钮 → 平台录音后端录 16kHz/16bit/mono WAV（临时目录）
          ├─ Windows：winmm (mciSendStringW)
          └─ macOS：AVFoundation (AVAudioRecorder，ctypes 直调，绕过 pyobjc 未打包问题)
        → 按配置生成识别链（宿主实例 → 自存硅基流动 → 自存 MiniMax）
        → POST multipart（file + model，Bearer 认证）→ JSON {"text": ...}
        → 头部引擎失败自动转链内下一个；全部失败报错收场
        → 文本回主线程 → input_area 光标处 insertText → 删除临时 WAV
```

录音后端按 `sys.platform` 分派（`_make_recorder`）：winmm 模块顶层绑定
`ctypes.windll`（Windows 专属符号），非 Windows 平台必须绕开其 import。

### 复用主程序已配置的服务商

配置项 `host_provider`（设置卡里的「配置来源」）存主程序服务商实例的配置 ID：

```
pool_for(plugin="voice-input", surface="ui")["model.config_for"]
  (config_id, capability_type="speech_recognition")
→ {API_URL, API_KEY(明文), 模型名称}
```

- 解析成功：该实例作为识别链首项，自存 Key 仍排后面作后备
- 未选、实例被删、实例没填 Key、或旧宿主忽略 `capability_type` 解析成 chat 实例：完全回退到原「硅基流动 → MiniMax」链路
- 依赖宿主 `ProviderDef.capability_type`（DriFox 0.7.1+）与 `model.config_for` 能力；manifest 已声明 `provider.list` / `model.config_for`

识别请求在 QThread 内执行（30 秒超时），不卡 UI；上传用标准库 urllib 手写
multipart（宿主未收集 requests，插件零第三方依赖）。按钮位置锚定
`after:quick-screenshot`（未安装该插件时降级到工具栏末尾）。

WAV 头解析与电平统计在 `wav_utils.py`（两端共用）。注意 AVAudioRecorder 会在
`fmt` 前插入 `JUNK`/`FLLR` 填充块（实测 data 偏移到 4096 字节），解析必须读够
8KB 头，否则时长统计失败。

macOS 侧 objc 调用必须包在 `_autorelease_pool()` 内（同一同步块进出）。objc 的
autorelease pool 是栈式的，Qt 每个事件结束都会 pop 自己的池；若把池作为字段跨事件
持有（start 建池、stop 时再 drain），中间任何一次事件都会把本池连带销毁，下一次
drain 触发 `AutoreleasePoolPage::badPop` → SIGABRT，宿主直接闪退且 Python 日志无痕迹。
`tests/smoke_recorder_mac.py` 在子进程里模拟 Qt 的每事件 push/pop 语义锁住这条约束。
