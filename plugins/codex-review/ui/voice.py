"""手动开始和停止录音，只把内存中的 WAV 交给语音输入插件。"""

import io
import wave

from PyQt5.QtCore import QBuffer, QIODevice


class Microphone:
    def __init__(self, parent):
        from PyQt5.QtMultimedia import QAudioDeviceInfo, QAudioFormat, QAudioInput

        device = QAudioDeviceInfo.defaultInputDevice()
        if device.isNull():
            raise ValueError("未找到麦克风。")
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleSize(16)
        fmt.setSampleType(QAudioFormat.SignedInt)
        fmt.setByteOrder(QAudioFormat.LittleEndian)
        fmt.setCodec("audio/pcm")
        if not device.isFormatSupported(fmt):
            fmt = device.nearestFormat(fmt)
        if fmt.sampleType() != QAudioFormat.SignedInt or fmt.sampleSize() != 16:
            raise ValueError("麦克风不支持 16 位 PCM。")
        self.fmt = fmt
        self.buffer = QBuffer(parent)
        self.buffer.open(QIODevice.WriteOnly)
        self.input = QAudioInput(device, fmt, parent)
        self.input.start(self.buffer)
        if self.input.error():
            self.finish()
            raise ValueError("无法开始录音，请检查麦克风权限。")

    def finish(self):
        self.input.stop()
        self.buffer.close()
        self.input.deleteLater()
        self.buffer.deleteLater()
        output = io.BytesIO()
        with wave.open(output, "wb") as stream:
            stream.setparams((self.fmt.channelCount(), 2, self.fmt.sampleRate(), 0, "NONE", ""))
            stream.writeframes(bytes(self.buffer.data()))
        return output.getvalue()
