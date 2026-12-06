---
description: 按心情选歌并保存为歌单
type: prompt
---

根据用户刚描述的心情和场景选歌。如果还没说想听什么，先问一句。先用 music_list 查看已有曲库，再用 search_music 核实候选歌曲；用 music_list 的 create 动作保存选中的真实曲目。用户要求播放时，用 music_list 的 play 动作播放该歌单。
