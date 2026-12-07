# -*- coding: utf-8 -*-
"""音频播放后端：QtMultimedia QMediaPlayer。

为什么不用 WebEngine 的 HTML5 Audio：
实测同一首网易云外链，在独立 WebEngine 页面里 `playing` 事件正常、
currentTime 推进、volume=1、muted=false，但**宿主内完全没声音**；
而主程序 `app/widgets/theme_music_player.py` 用 QMediaPlayer 播同一类
URL 正常出声。QtWebEngine 的音频输出在打包宿主里不可靠（音频服务
初始化时序 / 沙箱限制），因此播放交给 QMediaPlayer，WebEngine 只负责 UI。

设计：
- 单一 QMediaPlayer 实例，属于 MusicBridge（主线程）。
- JS 侧不再持有 <audio>，所有播放控制走桥方法。
- 状态变化（position/duration/state）通过 statusTick 信号推给 JS。
- 音源请求头（Referer）由 QMediaPlayer 无法自定义，因此对需要 Referer
  的平台，先用 urllib 探测可用性，播放时直接给 QMediaPlayer 原始 URL
  （实测网易云外链不校验 Referer 即可播放）。
"""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt5.QtNetwork import QNetworkRequest
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
from loguru import logger


class AudioEngine(QObject):
    """QMediaPlayer 封装，状态经信号推给 UI。"""

    #: 播放位置/时长变化（毫秒）
    positionChanged = pyqtSignal(int, int)
    #: 播放状态变化：playing / paused / stopped
    stateChanged = pyqtSignal(str)
    #: 播放结束（自然播完）
    finished = pyqtSignal()
    #: 出错（消息给用户看）
    errorOccurred = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._player: Optional[QMediaPlayer] = None
        self._volume = 70
        self._muted = False
        self._current_url = ""
        self._pending_play = False
        self._pending_seek = 0
        #: 用户是否希望「正在播放」。pause/stop 会清掉，用来区分
        #: 「被状态机吞掉的 play()」和「用户主动暂停」，避免兜底误续播。
        self._want_play = False
        self._play_watchdog: Optional[QTimer] = None

    # ── 惰性建后端 ────────────────────────────────────────
    def _ensure(self) -> QMediaPlayer:
        """首次播放才创建 QMediaPlayer。

        构造期建会拉起整个 QtMultimedia 栈（几十 ms），
        而工作台会预挂载所有插件页，不该为未使用的播放器付这个成本。
        """
        if self._player is not None:
            return self._player
        player = QMediaPlayer(self)
        player.setVolume(self._volume)
        player.setMuted(self._muted)
        player.stateChanged.connect(self._on_state_changed)
        player.mediaStatusChanged.connect(self._on_media_status)
        player.positionChanged.connect(self._on_position)
        player.durationChanged.connect(self._on_duration)
        player.error.connect(self._on_error)
        self._player = player
        return player

    # ── 槽 ────────────────────────────────────────────────
    def _on_state_changed(self, state: int) -> None:
        mapping = {
            QMediaPlayer.PlayingState: "playing",
            QMediaPlayer.PausedState: "paused",
            QMediaPlayer.StoppedState: "stopped",
        }
        self.stateChanged.emit(mapping.get(state, "stopped"))

    def _on_media_status(self, status: int) -> None:
        if status == QMediaPlayer.EndOfMedia:
            self.finished.emit()
        elif status == QMediaPlayer.InvalidMedia:
            # 必须落日志：这个回调是排查「宿主内播不了」的唯一现场，
            # 只 emit 给前端会让宿主日志里完全没有播放器侧证据。
            logger.warning(
                "[music-studio] 媒体状态 InvalidMedia url={} error={} errorString={}",
                self._current_url,
                self._player.error() if self._player else "?",
                self._player.errorString() if self._player else "?",
            )
            self.errorOccurred.emit("音源无法解码（可能已失效）")
        elif status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            # 延后一拍：这个回调是在 setMedia 的状态切换过程中触发的，
            # 同步调 play() 会被随后的状态复位吞掉（实测切歌后停在
            # StoppedState，媒体已就绪、时长也拿到了，就是不播）。
            QTimer.singleShot(0, self._apply_pending_and_play)

    def _apply_pending_and_play(self, force: bool = False) -> None:
        """媒体就绪后：先 seek 到断点，再播放。幂等。

        force=True 由兜底定时器传入。此时媒体**可能还没加载完**（网络流
        302 + 首包缓冲常常超过 1.2s），所以只推一次 play()，不消费
        _pending_play / _pending_seek——否则等真正的 LoadedMedia 到来时
        标志已清空，不会再自动播放，表现为「点歌后没声音，得手动点一次
        播放按钮」。手动点播放走 resume() → player.play()，那时媒体已就绪
        所以能出声，正好掩盖了这个 bug。
        """
        player = self._player
        if player is None:
            return

        if force and player.mediaStatus() not in (
            QMediaPlayer.LoadedMedia,
            QMediaPlayer.BufferedMedia,
        ):
            # 仍在加载：推一把（个别流式音源不报 LoadedMedia），pending 留着
            player.play()
            self._arm_play_watchdog()
            return

        timer = getattr(self, "_seek_fallback_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
        if self._pending_seek > 0:
            player.setPosition(self._pending_seek)
            self._pending_seek = 0
        if self._pending_play:
            self._pending_play = False
            player.play()
            self._arm_play_watchdog()

    def _arm_play_watchdog(self) -> None:
        """play() 之后复查一次：仍停着就再推一把。

        实测「播放中点另一首」：mediaStatus 已到 LoadedMedia、duration
        也拿到了，但 state 停在 StoppedState —— setMedia 的状态机把
        那次 play() 吞掉了。用户看到的就是「点了不播，必须再点一次
        播放键」。这里在 450ms 后复查，只在用户确实想播时补一次。
        """
        if self._play_watchdog is not None:
            try:
                self._play_watchdog.stop()
            except RuntimeError:
                pass
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._recheck_playing)
        timer.start(450)
        self._play_watchdog = timer

    def _recheck_playing(self) -> None:
        player = self._player
        if player is None or not self._want_play:
            return
        if player.state() == QMediaPlayer.PlayingState:
            return
        status = player.mediaStatus()
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            player.play()

    def _on_position(self, pos: int) -> None:
        dur = self._player.duration() if self._player else 0
        self.positionChanged.emit(pos, dur)

    def _on_duration(self, dur: int) -> None:
        pos = self._player.position() if self._player else 0
        self.positionChanged.emit(pos, dur)

    def _on_error(self, _err: int) -> None:
        msg = self._player.errorString() if self._player else "播放失败"
        self.errorOccurred.emit(msg or "播放失败")

    # ── 对外控制 ──────────────────────────────────────────
    def play_url(self, url: str, *, headers: Optional[dict[str, str]] = None, start_ms: int = 0) -> None:
        """加载并播放一个音频地址。

        顺序很重要：setMedia 后**不能立刻 play**。
        实测「立刻 play + LoadedMedia 时 setPosition」会让 seek 失效——
        播放已经从头推进，setPosition 被后续进度覆盖（停在 2.9s 而非 60s）。
        正确做法是等 LoadedMedia 再 setPosition + play。
        """
        if not url:
            self.errorOccurred.emit("音源地址为空")
            return
        player = self._ensure()
        self._current_url = url
        self._want_play = True
        self._pending_play = True
        self._pending_seek = max(0, int(start_ms or 0))
        request = QNetworkRequest(QUrl(url))
        for key, value in (headers or {}).items():
            if key and value:
                request.setRawHeader(str(key).encode("utf-8"), str(value).encode("utf-8"))
        player.setMedia(QMediaContent(request))
        # 兜底：若后端不报 LoadedMedia（某些流式音源），1.2s 后推一次 play()。
        # 用 force 模式：媒体没就绪时不消费 pending，等 LoadedMedia 再正式播。
        #
        # 必须先停掉上一个定时器：早期实现每次都 new 一个 QTimer 却不停旧的，
        # 连续切歌时旧定时器会在「新媒体还在加载」时触发 force play()，
        # 把刚 setMedia 的状态机打乱 —— 表现为后续歌曲全部 InvalidMedia，
        # 用户看到的就是「一首都播不了」。
        old_timer = getattr(self, "_seek_fallback_timer", None)
        if old_timer is not None:
            try:
                old_timer.stop()
            except RuntimeError:
                pass
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._apply_pending_and_play(force=True))
        timer.start(1200)
        self._seek_fallback_timer = timer

    def resume(self) -> None:
        if self._player is None:
            return
        self._want_play = True
        self._player.play()

    def pause(self) -> None:
        self._want_play = False
        self._pending_play = False
        if self._player is not None:
            self._player.pause()

    def stop(self) -> None:
        self._want_play = False
        self._pending_play = False
        if self._player is not None:
            self._player.stop()

    def seek(self, ms: int) -> None:
        if self._player is not None:
            self._player.setPosition(max(0, int(ms)))

    def set_volume(self, volume: int) -> None:
        """volume: 0~100。"""
        self._volume = max(0, min(100, int(volume)))
        if self._player is not None:
            self._player.setVolume(self._volume)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._player is not None:
            self._player.setMuted(self._muted)

    @property
    def volume(self) -> int:
        return self._volume

    @property
    def muted(self) -> bool:
        return self._muted

    def position(self) -> int:
        return self._player.position() if self._player else 0

    def duration(self) -> int:
        return self._player.duration() if self._player else 0

    def is_playing(self) -> bool:
        return bool(self._player and self._player.state() == QMediaPlayer.PlayingState)

    def shutdown(self) -> None:
        """释放解码器与音频设备。"""
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setMedia(QMediaContent())
            except Exception:  # noqa: BLE001
                pass
            try:
                self._player.deleteLater()
            except Exception:  # noqa: BLE001
                pass
            self._player = None
        self._current_url = ""
        logger.info("[music-studio] 音频后端已释放")
