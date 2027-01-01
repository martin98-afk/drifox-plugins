"""只解码本地壁纸。视频帧不进入会话和配置。"""

from pathlib import Path
from time import monotonic

from PyQt5.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QImage, QImageReader, QMovie

try:
    from PyQt5.QtMultimedia import QAbstractVideoSurface, QMediaContent, QMediaPlayer, QVideoFrame
except ImportError:
    QMediaPlayer = None

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SCENES = {
    "spectrum": "极光流光",
    "aurora": "极光湖畔",
    "ember": "落日余烬",
    "moon": "月夜",
    "mist": "山岚",
    "dune": "沙丘",
    "lagoon": "泻湖",
    "none": "纯色",
}


def source(key):
    if key == "spectrum":
        return ASSETS / "Prism-Spectrum.mp4"
    if key in SCENES:
        return ASSETS / (key + ".webp")
    return Path(key)


def picture(path, width=2560):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 64000000:
        return QImage()
    if max(size.width(), size.height()) > width:
        reader.setScaledSize(size.scaled(width, width, Qt.KeepAspectRatio))
    return reader.read()


def tint(image):
    if image.isNull():
        return None
    small = image.scaled(40, 28, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    colors = [small.pixelColor(x, y) for x in range(40) for y in range(28)]
    best = max(colors, key=lambda c: c.hsvSaturation() * min(180, c.value()))
    return best.hue() if best.hsvSaturation() > 45 else None


if QMediaPlayer:

    class Surface(QAbstractVideoSurface):
        ready = pyqtSignal(QImage)
        last = 0
        fps = 24

        def supportedPixelFormats(self, handleType):
            return [QVideoFrame.Format_RGB32, QVideoFrame.Format_ARGB32, QVideoFrame.Format_ARGB32_Premultiplied]

        def present(self, frame):
            now = monotonic()
            if frame.isValid() and now - self.last >= 0.9 / self.fps:
                image = frame.image()
                if not image.isNull():
                    self.last = now
                    self.ready.emit(image.copy())
            return True


class Wallpaper(QObject):
    changed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.image = QImage()
        self.soft = QImage()
        self.player = self.surface = self.movie = None
        self.key = self.hue = None
        self.running = False
        self.error = ""

    def close(self):
        if self.player:
            self.player.stop()
            self.player.setVideoOutput(None)
            self.player.deleteLater()
            self.surface.deleteLater()
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
        self.player = self.surface = self.movie = None
        self.running = False
        self.key = None

    def frame(self, image):
        if self.sender() and self.sender() not in (self.movie, self.surface):
            return
        if self.hue is None:
            self.hue = tint(image)
        self.image = image
        self.soft = image.scaledToWidth(100, Qt.SmoothTransformation) if not image.isNull() else image
        self.changed.emit()

    def load(self, key):
        if key == self.key:
            return
        self.close()
        self.key = key
        self.hue = None
        self.error = ""
        path = source(key)
        video = path.suffix.lower() in (".mp4", ".mov", ".webm", ".m4v")
        fallback = ASSETS / "preview.jpg"
        poster = QImage() if key == "none" else picture(fallback if video else path)
        if poster.isNull() and key != "none":
            self.error = "壁纸不可用，已显示极光预览"
            poster = picture(fallback)
        self.image = poster
        self.soft = poster.scaledToWidth(100, Qt.SmoothTransformation) if not poster.isNull() else poster
        self.hue = tint(poster)
        if video and QMediaPlayer and path.is_file():
            if key != "spectrum":
                self.hue = None
            self.surface = Surface(self)
            self.surface.ready.connect(self.frame)
            self.player = QMediaPlayer(self, QMediaPlayer.VideoSurface)
            self.player.setMuted(True)
            self.player.setVideoOutput(self.surface)
            self.player.mediaStatusChanged.connect(self.status)
            self.player.setMedia(QMediaContent(QUrl.fromLocalFile(str(path))))
        elif video:
            self.error = "视频解码不可用，已显示静态预览"
        elif (
            path.suffix.lower() in (".gif", ".webp") and path.is_file() and QImageReader(str(path)).supportsAnimation()
        ):
            self.movie = QMovie(str(path), parent=self)
            self.movie.frameChanged.connect(self.movie_frame)
        self.changed.emit()

    def movie_frame(self):
        if self.movie:
            self.frame(self.movie.currentImage())

    def status(self, status):
        if self.sender() is not self.player or not self.player:
            return
        if status == QMediaPlayer.EndOfMedia and self.running:
            self.player.setPosition(0)
            self.player.play()
        elif status == QMediaPlayer.InvalidMedia:
            self.error = "系统无法解码此视频，已显示静态预览"
            self.changed.emit()

    def play(self, active, fps):
        if self.surface:
            self.surface.fps = fps
        if active == self.running:
            return
        self.running = active
        if self.player:
            if active:
                self.player.play()
            else:
                self.player.pause()
        if self.movie:
            if active and self.movie.state() == QMovie.NotRunning:
                self.movie.start()
            else:
                self.movie.setPaused(not active)
