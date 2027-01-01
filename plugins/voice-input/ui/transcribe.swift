import Foundation
import AVFoundation
import Speech

// 仅使用已安装的普通话模型。音频由标准输入传入，不写磁盘。
if #available(macOS 26.0, *) {
    guard SpeechTranscriber.isAvailable,
          let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: "zh_CN")),
          await SpeechTranscriber.installedLocales.contains(where: { $0.identifier == locale.identifier })
    else { exit(2) }
    if CommandLine.arguments.contains("--check") { exit(0) }

    let transcriber = SpeechTranscriber(locale: locale, preset: .transcription)
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    let data = FileHandle.standardInput.readDataToEndOfFile()
    let count = AVAudioFrameCount(data.count / 2)
    guard count > 0,
          let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: false),
          let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: count),
          let samples = buffer.int16ChannelData?[0]
    else { exit(3) }
    buffer.frameLength = count
    data.copyBytes(to: UnsafeMutableRawBufferPointer(start: samples, count: Int(count) * 2))
    let inputs = AsyncStream<AnalyzerInput> { stream in
        stream.yield(AnalyzerInput(buffer: buffer))
        stream.finish()
    }
    do {
        try await analyzer.start(inputSequence: inputs)
        async let finish: Void = analyzer.finalizeAndFinishThroughEndOfInput()
        var text = ""
        for try await result in transcriber.results {
            if result.isFinal { text += String(result.text.characters) }
        }
        try await finish
        print(text)
    } catch { exit(4) }
} else { exit(5) }
