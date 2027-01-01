package app.herotux.ada.remote

import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.BufferedOutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean

/** Streams microphone audio as mono float32 LE, 16 kHz, without recording it to storage. */
class PhoneMicStreamer(
    private val onState: (String) -> Unit
) {
    private val running = AtomicBoolean(false)
    @Volatile private var socket: Socket? = null
    @Volatile private var recorder: AudioRecord? = null
    @Volatile private var worker: Thread? = null

    fun start(host: String, password: String) {
        if (!running.compareAndSet(false, true)) return
        worker = Thread({
            var localRecorder: AudioRecord? = null
            try {
                val minBuffer = AudioRecord.getMinBufferSize(
                    RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
                )
                require(minBuffer > 0) { "AudioRecord buffer configuration failed: $minBuffer" }
                localRecorder = AudioRecord(
                    MediaRecorder.AudioSource.VOICE_RECOGNITION,
                    RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    maxOf(minBuffer, FRAME_SAMPLES * 4)
                )
                check(localRecorder.state == AudioRecord.STATE_INITIALIZED) { "Microphone initialization failed" }
                recorder = localRecorder
                val connection = Socket()
                socket = connection
                connection.tcpNoDelay = true
                connection.connect(InetSocketAddress(host, PORT), 5000)
                val output = BufferedOutputStream(connection.getOutputStream(), 16 * 1024)
                output.write((password + "\n").toByteArray(Charsets.UTF_8))
                output.flush()
                val acknowledgement = ByteArray(3)
                var received = 0
                while (received < acknowledgement.size) {
                    val count = connection.getInputStream().read(acknowledgement, received, acknowledgement.size - received)
                    if (count < 0) throw IllegalStateException("Dashboard rejected microphone authentication")
                    received += count
                }
                check(String(acknowledgement, Charsets.UTF_8) == "OK\\n") { "Dashboard rejected microphone authentication" }

                val pcm = ShortArray(FRAME_SAMPLES)
                val bytes = ByteBuffer.allocate(FRAME_SAMPLES * 4).order(ByteOrder.LITTLE_ENDIAN)
                localRecorder.startRecording()
                onState("میکروفون گوشی فعال است؛ صدا زنده منتقل می‌شود.")
                while (running.get()) {
                    val count = localRecorder.read(pcm, 0, pcm.size, AudioRecord.READ_BLOCKING)
                    if (count < 0) throw IllegalStateException("Microphone read failed: $count")
                    if (count == 0) continue
                    bytes.clear()
                    for (i in 0 until count) {
                        bytes.putFloat(pcm[i] / 32768.0f)
                    }
                    output.write(bytes.array(), 0, count * 4)
                    output.flush()
                }
            } catch (error: Exception) {
                if (running.get()) onState("انتقال صدای گوشی قطع شد: ${error.message ?: error.javaClass.simpleName}")
            } finally {
                running.set(false)
                try { localRecorder?.stop() } catch (_: Exception) {}
                try { localRecorder?.release() } catch (_: Exception) {}
                recorder = null
                try { socket?.close() } catch (_: Exception) {}
                socket = null
                onState("میکروفون رزبری‌پای انتخاب شده است.")
            }
        }, "ada-phone-microphone").apply { isDaemon = true; start() }
    }

    fun stop() {
        running.set(false)
        try { socket?.close() } catch (_: Exception) {}
        try { recorder?.stop() } catch (_: Exception) {}
        worker?.join(1200)
        worker = null
    }

    fun isRunning(): Boolean = running.get()

    companion object {
        private const val RATE = 16000
        private const val FRAME_SAMPLES = 640 // 40 ms
        private const val PORT = 8766
    }
}
