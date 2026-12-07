# 更新日志

本文件记录 music-studio 插件的变更。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-07

### 新增

- 工作台页签形态的音乐播放器，首次显示才创建 WebEngine，关闭页签即停播并销毁。
- 六路音源：Meting 聚合、网易云音乐、B 站、QQ 音乐（仅浏览）、Audius、Internet Archive，顶栏随时切换。
- 四个视图：发现（榜单 / 推荐歌单 / 播客）、搜索（单曲 / 歌手 / 专辑 / 歌单 / 播客）、歌词（逐句高亮、点击跳转、封面虚化背景）、我的（本地歌单与喜欢）。
- 播放队列与顺序 / 列表循环 / 单曲循环 / 随机四种模式，音量、静音、低干扰模式。
- 列表预检可播性：并发探测后把不可播曲目置灰并标注原因。
- 键盘快捷键：空格、方向键、M 静音、L 歌词，只在播放器内且焦点不在输入框时生效。
- 播放交给宿主 QMediaPlayer，规避打包宿主里 WebEngine HTML5 Audio 无声的问题。