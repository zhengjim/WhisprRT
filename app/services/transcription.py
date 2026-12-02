"""
语音转写服务
"""
import asyncio
import json
import os
import queue
import re
import tempfile
import threading
import time
import wave
from collections import deque
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

import numpy as np

from app import config as app_config
from app.config import BLOCK_SIZE, DEFAULT_LANGUAGE, SAMPLE_RATE
from app.core.logging import logger
from app.services import audio as audio_module
from app.services.audio import audio_service
from app.services.streaming import StreamingTranscriber, suppress_hallucinations, Word
from app.services.vad import VoiceActivityDetector
from app.services.whisper import whisper_service

try:
    from app.services.storage import storage_service as _default_storage
except Exception:
    _default_storage = None

try:
    from app.services.settings import settings_service as _default_settings
except Exception:
    _default_settings = None

EXPORT_FORMATS = getattr(app_config, "EXPORT_FORMATS", ("txt", "md", "srt", "json"))
SPEAKER_LABELS = {"me": "我", "system": "对方"}
ALLOWED_MEDIA_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".mp4", ".ogg", ".flac", ".webm", ".aac", ".mov", ".mkv", ".wma",
}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB


def _format_srt_timestamp(seconds):
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours = total_ms // 3_600_000
    minutes = (total_ms % 3_600_000) // 60_000
    secs = (total_ms % 60_000) // 1000
    millis = total_ms % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _parse_hms_timestamp(stamp):
    try:
        parts = [int(part) for part in str(stamp).split(":")]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
    except (ValueError, TypeError):
        pass
    return 0.0


def _rms_value(samples):
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples * samples)))


def _rms_to_meter(samples):
    """将 float32 波形 RMS 映射为 0.0~1.0 的视觉电平。"""
    rms = _rms_value(samples)
    if rms <= 1e-5:
        return 0.0
    # 语音常见 RMS 在 0.003~0.2 之间，用平方根压缩让低音量也清晰可见
    return round(min(1.0, float(np.sqrt(rms / 0.22))), 3)


def _speaker_display(speaker):
    return SPEAKER_LABELS.get(speaker or "", "")


def _decode_wav_stdlib(file_path, target_rate=SAMPLE_RATE):
    """使用标准库 wave 作为纯 WAV 文件的零依赖兜底解码器。"""
    with wave.open(file_path, "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sampwidth == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 1:
        audio = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"不支持的 WAV 位深: {sampwidth * 8}-bit")
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1).astype(np.float32)
    if framerate != target_rate:
        resampler = getattr(audio_module, "resample_audio", None)
        if resampler is not None:
            audio = resampler(audio, framerate, target_rate)
        else:
            ratio = float(target_rate) / float(framerate)
            out_frames = max(1, int(round(audio.shape[0] * ratio)))
            src_x = np.linspace(0.0, 1.0, num=audio.shape[0], endpoint=False)
            dst_x = np.linspace(0.0, 1.0, num=out_frames, endpoint=False)
            audio = np.interp(dst_x, src_x, audio).astype(np.float32)
    return np.ascontiguousarray(audio, dtype=np.float32)


def _decode_with_pyav(file_path, target_rate=SAMPLE_RATE):
    """直接使用 PyAV 解码并重采样为 16kHz float32 单声道，兼容最新 PyAV 版本。"""
    import av

    resampler = av.AudioResampler(format="fltp", layout="mono", rate=target_rate)
    chunks = []
    with av.open(file_path) as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise ValueError("文件中未检测到音轨")
        stream = audio_streams[0]
        for frame in container.decode(stream):
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                if arr.ndim > 1:
                    arr = arr.reshape(-1)
                chunks.append(np.asarray(arr, dtype=np.float32))
        for resampled in resampler.resample(None):
            arr = resampled.to_ndarray()
            if arr.ndim > 1:
                arr = arr.reshape(-1)
            chunks.append(np.asarray(arr, dtype=np.float32))
    if not chunks:
        return np.empty(0, dtype=np.float32)
    return np.ascontiguousarray(np.concatenate(chunks), dtype=np.float32)


def decode_audio_bytes(data, filename, target_rate=SAMPLE_RATE):
    """将上传的音视频字节流解码为 16kHz float32 单声道波形。"""
    suffix = Path(filename or "audio.wav").suffix.lower() or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        try:
            return _decode_with_pyav(tmp_path, target_rate=target_rate)
        except Exception as exc:
            if suffix == ".wav":
                logger.warning("PyAV 解码 WAV 失败，尝试标准库解码: %s", exc)
                return _decode_wav_stdlib(tmp_path, target_rate=target_rate)
            raise RuntimeError(f"无法解码音视频文件（{suffix}）: {exc}") from exc
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


class TranscriptionService:
    """语音转写服务类"""

    LEVEL_EMIT_INTERVAL = 0.1

    def __init__(self, storage=None):
        """初始化转写服务"""
        self.storage = storage if storage is not None else _default_storage
        self.q = queue.Queue()
        self.transcript = []
        self.running = False
        self.paused = False
        self.file_transcribing = False
        self.current_language = DEFAULT_LANGUAGE
        self.connected_websockets = set()
        self.start_time = None
        self.display_mode = "segments"
        self.loop = None
        self.mix_lock = threading.Condition()
        self.system_blocks = deque()
        self.system_enabled = False
        self.mic_enabled = True
        self.system_audio_enabled = True
        self.stop_requested = threading.Event()
        self._pause_flush = threading.Event()
        self.worker = None
        self.state_lock = threading.Lock()
        self.partial_text = ""
        self.session_id = 0
        self.current_session_id = None
        self.current_session_title = ""
        self.next_segment_id = 0
        self.backlog_warned = False
        self._mic_level = 0.0
        self._system_level = 0.0
        self._last_level_emit = 0.0
        self._elapsed_seconds = 0.0
        self._active_started_at = None
        # 双通道说话人归属时间轴: (start_sec, end_sec, mic_rms, sys_rms)
        self._source_timeline = deque(maxlen=2400)
        self._stream_samples = 0
        self._last_block_mic_rms = 0.0
        self._last_block_sys_rms = 0.0

    def to_mono(self, indata):
        """多声道取平均，得到一条波形"""
        audio = np.asarray(indata, dtype=np.float32)
        if audio.ndim == 1:
            return np.ascontiguousarray(audio)
        return np.mean(audio, axis=1).astype(np.float32)

    def _emit_audio_levels_if_due(self, force=False):
        now = time.monotonic()
        if not force and now - self._last_level_emit < self.LEVEL_EMIT_INTERVAL:
            return
        self._last_level_emit = now
        self.emit("audio_level", {
            "mic": self._mic_level if self.mic_enabled else 0.0,
            "system": self._system_level if (self.system_enabled and self.system_audio_enabled) else 0.0,
            "system_enabled": self.system_enabled and self.system_audio_enabled,
            "mic_enabled": self.mic_enabled,
        })

    def set_audio_sources(self, mic_enabled=None, system_enabled=None):
        """实时开关麦克风与电脑音频，支持录音中随时切换且不中断当前会话。"""
        has_system_device = getattr(audio_service, "system_device", None) is not None
        if system_enabled is True and not has_system_device:
            return {
                "status": "error",
                "message": "请先在「电脑音频」中选择回环设备，再开启电脑音频",
                "mic_enabled": self.mic_enabled,
                "system_enabled": False,
                "has_system_device": False,
            }
        with self.state_lock:
            if mic_enabled is not None:
                self.mic_enabled = bool(mic_enabled)
                if not self.mic_enabled:
                    self._mic_level = 0.0
            if system_enabled is not None:
                self.system_audio_enabled = bool(system_enabled)
                if not self.system_audio_enabled:
                    self._system_level = 0.0
        if system_enabled is False:
            with self.mix_lock:
                self.system_blocks.clear()
                self.mix_lock.notify_all()
        effective_system = self.system_audio_enabled and has_system_device
        payload = {
            "mic_enabled": self.mic_enabled,
            "system_enabled": effective_system,
            "has_system_device": has_system_device,
        }
        self._emit_audio_levels_if_due(force=True)
        self.emit("audio_sources", payload)
        logger.info("实时音频源切换: mic=%s, system=%s", self.mic_enabled, effective_system)
        return {"status": "success", **payload}

    def microphone_callback(self, indata, frames, time_info, status):
        """Record capture timestamps so the worker can align the two inputs."""
        if status:
            logger.warning(f"麦克风状态异常: {status}")
        if self.paused:
            return
        mono = self.to_mono(indata)
        if self.mic_enabled:
            self._mic_level = _rms_to_meter(mono)
            block = mono
        else:
            # 关闭麦克风时保留采样时钟，仅将麦克风信号置零，确保电脑音频仍可独立转写
            self._mic_level = 0.0
            block = np.zeros(len(mono), dtype=np.float32)
        self._emit_audio_levels_if_due()
        self.q.put((float(time_info.inputBufferAdcTime), block, time.monotonic()))

    def system_callback(self, indata, frames, time_info, status):
        """Buffer system audio by capture time, independently of inference."""
        if status:
            logger.warning(f"电脑音频状态异常: {status}")
        if self.paused or not self.system_audio_enabled:
            self._system_level = 0.0
            return
        block = self.to_mono(indata)
        self._system_level = _rms_to_meter(block)
        with self.mix_lock:
            self.system_blocks.append((float(time_info.inputBufferAdcTime), block))
            self.mix_lock.notify_all()

    def mix_audio(self, start, mic, arrived):
        self._last_block_mic_rms = _rms_value(mic) if self.mic_enabled else 0.0
        self._last_block_sys_rms = 0.0
        if not self.system_enabled or not self.system_audio_enabled:
            return mic
        end = start + len(mic) / SAMPLE_RATE
        mixed = mic.copy()
        sys_accum = np.zeros_like(mic)
        with self.mix_lock:
            # Give the other input callback a bounded chance to arrive. ADC
            # timestamps, not callback order, decide which samples overlap.
            deadline = arrived + 0.2
            while not self.stop_requested.is_set() and not self.paused and self.system_audio_enabled:
                if self.system_blocks:
                    last_start, last = self.system_blocks[-1]
                    if last_start + len(last) / SAMPLE_RATE >= end:
                        break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.mix_lock.wait(remaining)
            if not self.system_audio_enabled:
                self.system_blocks.clear()
                return mic
            while self.system_blocks:
                block_start, block = self.system_blocks[0]
                block_end = block_start + len(block) / SAMPLE_RATE
                if block_end <= start:
                    self.system_blocks.popleft()
                    continue
                if block_start >= end:
                    break
                mic_at = max(0, round((block_start - start) * SAMPLE_RATE))
                sys_at = max(0, round((start - block_start) * SAMPLE_RATE))
                count = min(len(mic) - mic_at, len(block) - sys_at)
                if count > 0:
                    segment_sys = block[sys_at:sys_at + count]
                    mixed[mic_at:mic_at + count] += segment_sys
                    sys_accum[mic_at:mic_at + count] += segment_sys
                if block_end <= end:
                    self.system_blocks.popleft()
                else:
                    break
        self._last_block_sys_rms = _rms_value(sys_accum)
        return np.clip(mixed, -1.0, 1.0)

    def _record_source_energy(self, num_samples):
        start_sec = self._stream_samples / SAMPLE_RATE
        self._stream_samples += num_samples
        end_sec = self._stream_samples / SAMPLE_RATE
        if self.system_enabled:
            self._source_timeline.append(
                (start_sec, end_sec, self._last_block_mic_rms, self._last_block_sys_rms)
            )

    def infer_speaker(self, start_sec, end_sec):
        """在开启双音源时，基于对应时间窗内麦克风与系统音频的加权能量比判断说话人。"""
        if not self.system_enabled or not self._source_timeline:
            return ""
        win_start = max(0.0, float(start_sec))
        win_end = max(win_start + 0.05, float(end_sec))

        def _weighted_avg(lo, hi):
            total_w = 0.0
            mic_sum = 0.0
            sys_sum = 0.0
            for seg_start, seg_end, mic_rms, sys_rms in self._source_timeline:
                overlap = min(seg_end, hi) - max(seg_start, lo)
                if overlap > 0:
                    total_w += overlap
                    mic_sum += mic_rms * overlap
                    sys_sum += sys_rms * overlap
            if total_w <= 0:
                return None
            return mic_sum / total_w, sys_sum / total_w

        avg = _weighted_avg(win_start, win_end)
        if avg is None:
            avg = _weighted_avg(max(0.0, win_start - 0.15), win_end + 0.15)
        if avg is None:
            return ""
        mic_avg, sys_avg = avg
        floor = 0.003
        if mic_avg < floor and sys_avg < floor:
            return ""
        if sys_avg >= mic_avg * 1.15 and sys_avg >= floor:
            return "system"
        if mic_avg >= sys_avg * 1.15 and mic_avg >= floor:
            return "me"
        return "system" if sys_avg > mic_avg else "me"

    async def broadcast_to_websockets(self, event_type, data):
        """
        向所有连接的WebSocket客户端广播消息

        Args:
            event_type: 事件类型
            data: 要发送的数据
        """
        stale = []
        for websocket in list(self.connected_websockets):
            try:
                await websocket.send_json({"event": event_type, "data": data})
            except Exception as e:
                logger.debug(f"WebSocket发送消息失败，移除断开连接: {str(e)}")
                stale.append(websocket)
        for websocket in stale:
            self.connected_websockets.discard(websocket)

    def set_event_loop(self, loop):
        """记录服务器事件循环，供录音线程跨线程推送"""
        self.loop = loop

    def emit(self, event_type, data):
        """从录音线程把消息提交回服务器事件循环"""
        loop = self.loop
        if loop is None or not loop.is_running():
            logger.debug(f"事件循环不可用，跳过推送 {event_type}")
            return
        try:
            asyncio.run_coroutine_threadsafe(
                self.broadcast_to_websockets(event_type, data),
                loop,
            )
        except Exception as e:
            logger.error(f"提交推送失败: {str(e)}")

    def prepare_audio(self, audio_data):
        """
        整理成模型可接受的 float32 波形。

        不做峰值归一化。房间底噪一旦被拉到满幅，Whisper 会稳定输出同一句幻觉。
        """
        audio = np.nan_to_num(audio_data.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        return np.clip(audio, -1.0, 1.0)

    def _current_duration_seconds(self):
        total = self._elapsed_seconds
        if self.running and not self.paused and self._active_started_at is not None:
            total += max(0.0, time.monotonic() - self._active_started_at)
        return round(total, 2)

    def _persist_current_session(self, duration_seconds=None):
        if self.storage is None or self.current_session_id is None:
            return
        try:
            self.storage.save_segments(
                self.current_session_id,
                list(self.transcript),
                duration_seconds=duration_seconds if duration_seconds is not None else self._current_duration_seconds(),
            )
        except Exception as exc:
            logger.warning("保存会话到本地数据库失败: %s", exc)

    def _publish_stream(self, kind, data):
        if kind == "final":
            self._append_confirmed(data)
        elif kind == "partial":
            self.partial_text = data["text"]
            self.emit("transcription_partial", data)
        elif kind == "notice":
            self.emit("notice", data)
        elif kind == "metrics":
            logger.info("流式推理耗时 %.2fs，音频窗口 %.2fs，待处理块 %d",
                        data["seconds"], data["buffer_seconds"], self.q.qsize())
            backlog = self.q.qsize() * BLOCK_SIZE / SAMPLE_RATE
            if backlog > 3 and not self.backlog_warned:
                self.backlog_warned = True
                self.emit("notice", {"message": "转写正在追赶音频，请稍候。"})
            elif backlog < 1:
                self.backlog_warned = False

    def _append_confirmed(self, data):
        """Group stable text for display without changing the audio window."""
        utterance = data["utterance"]
        fallback_end = float(data.get("end", data["start"]))
        words = data.get("words") or [{"text": data["text"], "start": data["start"], "end": fallback_end}]
        raw = "".join(word["text"] for word in words)
        times = [float(word["start"]) for word in words for _ in word["text"]]
        end_times = [float(word.get("end", word["start"])) for word in words for _ in word["text"]]
        left = len(raw) - len(raw.lstrip())
        right = len(raw.rstrip())
        text = raw[left:right]
        times = times[left:right]
        end_times = end_times[left:right]
        if not text:
            return

        # Match the previous behavior for English words split between updates.
        previous = self.transcript[-1] if self.transcript else None
        if (previous and previous.get("utterance") == utterance
                and previous["text"][-1:].isascii() and previous["text"][-1:].isalnum()
                and text[:1].isascii() and text[:1].isalnum()):
            text = " " + text
            times = [times[0]] + times
            end_times = [end_times[0]] + end_times

        touched = []
        closers = '”’」』》）)]'
        explicit_speaker = data.get("speaker")
        for index, char in enumerate(text):
            previous = self.transcript[-1] if self.transcript else None
            same = previous is not None and previous.get("utterance") == utterance
            last = previous["text"].rstrip() if same else ""
            terminal = bool(re.search(r'[。！？!?]+[”’」』》）)\]]*$', last))
            dot_terminal = bool(re.search(r'\.[”’」』》）)\]]*$', last))
            if dot_terminal and char.isdigit() and re.search(r'\d\.$', last):
                dot_terminal = False
            terminal |= dot_terminal
            split = not same or ((terminal or len(last) >= 120)
                                 and char not in closers + '。！？!?.')
            if split:
                if char.isspace():
                    continue
                start_sec = max(0.0, times[index])
                end_sec = max(start_sec, end_times[index])
                seconds = int(start_sec)
                stamp = f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
                speaker = explicit_speaker if explicit_speaker is not None else self.infer_speaker(start_sec, end_sec)
                previous = {
                    "text": "",
                    "timestamp": stamp,
                    "start_seconds": round(start_sec, 3),
                    "end_seconds": round(end_sec, 3),
                    "speaker": speaker,
                    "utterance": utterance,
                    "segment_id": self.next_segment_id,
                }
                self.next_segment_id += 1
                self.transcript.append(previous)
                touched.append((previous, False))
            elif not touched or touched[-1][0] is not previous:
                touched.append((previous, True))
            previous["text"] += char
            previous["end_seconds"] = round(max(previous.get("end_seconds", 0.0), end_times[index]), 3)
            if explicit_speaker is None and self.system_enabled:
                inferred = self.infer_speaker(previous["start_seconds"], previous["end_seconds"])
                if inferred:
                    previous["speaker"] = inferred

        self._persist_current_session()
        for item, replace in touched:
            self.emit("transcription", {**item, "replace": replace})

    def listen_loop(self):
        """Capture continuously, support pause/resume, then drain all captured audio before stopping."""
        logger.info("开始语音转写线程")

        def transcribe(audio):
            previous_device = whisper_service.device
            prepared = self.prepare_audio(audio)
            hotwords = _default_settings.get_hotwords() if _default_settings is not None else ""
            if hotwords:
                try:
                    result = whisper_service.transcribe(prepared, self.current_language, hotwords=hotwords)
                except TypeError:
                    result = whisper_service.transcribe(prepared, self.current_language)
            else:
                result = whisper_service.transcribe(prepared, self.current_language)
            if whisper_service.device != previous_device:
                self.emit("backend", {"backend": whisper_service.backend, "device": whisper_service.device})
            return result

        try:
            voice_detector = VoiceActivityDetector(SAMPLE_RATE)
        except Exception as exc:
            logger.warning("语音检测不可用，使用基础音量检测: %s", exc)
            self.emit("notice", {"message": "语音检测不可用，已切换为基础音量检测。"})
            voice_detector = None

        engine = StreamingTranscriber(
            transcribe,
            self._publish_stream,
            sample_rate=SAMPLE_RATE,
            voice_detector=voice_detector,
        )
        failed = False
        try:
            with ExitStack() as stack:
                stack.enter_context(audio_service.create_input_stream(
                    samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                    callback=self.microphone_callback, blocksize=BLOCK_SIZE,
                    device=audio_service.current_device,
                ))
                system_device = audio_service.system_device
                if system_device is not None:
                    try:
                        channels = audio_service.capture_channels(system_device, preferred=2)
                        stack.enter_context(audio_service.create_input_stream(
                            samplerate=SAMPLE_RATE, channels=channels, dtype="float32",
                            callback=self.system_callback, blocksize=BLOCK_SIZE,
                            device=system_device,
                        ))
                        self.system_enabled = True
                    except Exception as exc:
                        logger.error("电脑音频打开失败，仅转写麦克风: %s", exc)
                        self.emit("error", {"message": f"电脑音频打开失败，仅转写麦克风: {exc}"})
                while not self.stop_requested.is_set():
                    if self._pause_flush.is_set():
                        # 暂停时立刻排空已采集缓冲并确认当前句，避免暂停丢字
                        while True:
                            try:
                                start, mic, arrived = self.q.get_nowait()
                            except queue.Empty:
                                break
                            mixed = self.mix_audio(start, mic, arrived)
                            self._record_source_energy(len(mixed))
                            engine.feed(mixed, defer=True)
                        engine.finish()
                        self._pause_flush.clear()
                        continue
                    try:
                        start, mic, arrived = self.q.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    mixed = self.mix_audio(start, mic, arrived)
                    self._record_source_energy(len(mixed))
                    engine.feed(mixed, defer=not self.q.empty())
            # Streams are closed, so no new capture can race the drain.
            while True:
                try:
                    start, mic, arrived = self.q.get_nowait()
                except queue.Empty:
                    break
                mixed = self.mix_audio(start, mic, arrived)
                self._record_source_energy(len(mixed))
                engine.feed(mixed, defer=True)
            engine.finish()
        except Exception as exc:
            failed = True
            logger.exception("流式转写失败")
            self.emit("error", {"message": f"转写中断，未确认的音频可能未保存: {exc}"})
        finally:
            final_duration = self._current_duration_seconds()
            with self.state_lock:
                self.running = False
                self.paused = False
                self._pause_flush.clear()
                self.system_enabled = False
                self._mic_level = 0.0
                self._system_level = 0.0
                self._active_started_at = None
                self._elapsed_seconds = final_duration
            # 如果本次录制完全没有识别到任何文字，删除空会话以免历史列表堆满空白条目
            if self.storage is not None and self.current_session_id is not None:
                if self.transcript:
                    self._persist_current_session(duration_seconds=final_duration)
                else:
                    try:
                        self.storage.delete_session(self.current_session_id)
                        self.current_session_id = None
                        self.current_session_title = ""
                    except Exception:
                        pass
            self._emit_audio_levels_if_due(force=True)
            self.emit("sessions_updated", {"session_id": self.current_session_id})
            self.emit("status", {
                "status": "failed" if failed else "stopped",
                "session_id": self.current_session_id,
                "session_title": self.current_session_title,
            })
            logger.info("语音转写线程已停止")

    def start(self):
        if not getattr(whisper_service, "is_ready", True):
            model_status = getattr(whisper_service, "status", "idle")
            if model_status == "loading":
                return {"status": "error", "message": "模型正在加载中，请稍候完成后再开始转写"}
            error = getattr(whisper_service, "load_error", None)
            detail = f"：{error}" if error else ""
            return {"status": "error", "message": f"模型尚未就绪，请先检查或重新加载模型{detail}"}

        with self.state_lock:
            if self.file_transcribing:
                return {"status": "error", "message": "正在转写音视频文件，请等待完成后再开始录音"}
            if self.running:
                return {"status": "already_started"}
            self.q = queue.Queue()
            with self.mix_lock:
                self.system_blocks.clear()
            self.stop_requested.clear()
            self._pause_flush.clear()
            self.running = True
            self.paused = False
            self.transcript = []
            self.next_segment_id = 0
            self.partial_text = ""
            self.backlog_warned = False
            self._mic_level = 0.0
            self._system_level = 0.0
            self._last_level_emit = 0.0
            self._elapsed_seconds = 0.0
            self._active_started_at = time.monotonic()
            self._source_timeline.clear()
            self._stream_samples = 0
            self._last_block_mic_rms = 0.0
            self._last_block_sys_rms = 0.0
            self.session_id += 1
            self.start_time = time.time()
            self.current_session_title = f"语音记录 {datetime.now().strftime('%m-%d %H:%M')}"
            if self.storage is not None:
                try:
                    self.current_session_id = self.storage.create_session(
                        title=self.current_session_title,
                        source="live",
                        model=getattr(whisper_service, "model_name", ""),
                        language=self.current_language,
                    )
                except Exception as exc:
                    logger.warning("创建历史会话失败: %s", exc)
                    self.current_session_id = None
            else:
                self.current_session_id = None
            self.worker = threading.Thread(target=self.listen_loop, daemon=True)
            self.worker.start()
        return {
            "status": "started",
            "session_id": self.current_session_id,
            "session_title": self.current_session_title,
        }

    def pause(self):
        """暂停录音并收尾当前句，保留上下文以便稍后继续。"""
        with self.state_lock:
            if not self.running:
                return {"status": "error", "message": "当前未在进行转写"}
            if self.stop_requested.is_set():
                return {"status": "error", "message": "正在停止转写，无法暂停"}
            if self.paused:
                return {"status": "already_paused"}
            if self._active_started_at is not None:
                self._elapsed_seconds += max(0.0, time.monotonic() - self._active_started_at)
                self._active_started_at = None
            self.paused = True
            self._mic_level = 0.0
            self._system_level = 0.0
            self._pause_flush.set()
        with self.mix_lock:
            self.mix_lock.notify_all()
        self._emit_audio_levels_if_due(force=True)
        self.emit("status", {"status": "paused", "elapsed_seconds": round(self._elapsed_seconds, 2)})
        return {"status": "paused", "elapsed_seconds": round(self._elapsed_seconds, 2)}

    def resume(self):
        """从暂停状态恢复录音，继续追加到同一会话。"""
        with self.state_lock:
            if not self.running:
                return {"status": "error", "message": "当前未在进行转写"}
            if not self.paused:
                return {"status": "already_running"}
            with self.mix_lock:
                self.system_blocks.clear()
            self.paused = False
            self._active_started_at = time.monotonic()
        self.emit("status", {"status": "resumed", "elapsed_seconds": round(self._elapsed_seconds, 2)})
        return {"status": "resumed", "elapsed_seconds": round(self._elapsed_seconds, 2)}

    def stop(self):
        with self.state_lock:
            if not self.running:
                return {"status": "already_stopped"}
            self.stop_requested.set()
        with self.mix_lock:
            self.mix_lock.notify_all()
        return {"status": "stopping"}

    def shutdown(self, timeout=5.0):
        """应用退出时优雅停止转写线程。"""
        worker = None
        with self.state_lock:
            if self.running:
                self.stop_requested.set()
                worker = self.worker
        with self.mix_lock:
            self.mix_lock.notify_all()
        if worker is not None and worker.is_alive():
            worker.join(timeout=timeout)

    def clear(self):
        """清空当前工作区显示（已保存的历史记录仍保留在历史列表中）。"""
        if self.running or self.file_transcribing:
            return {"status": "error", "message": "请先停止转写，等待收尾完成后再清空"}
        self.transcript = []
        self.partial_text = ""
        self.current_session_id = None
        self.current_session_title = ""
        self.next_segment_id = 0
        logger.info("清空当前转写工作区")
        return {"status": "cleared"}

    def load_session(self, session_id):
        """将指定的历史会话载入当前工作区。"""
        if self.running or self.file_transcribing:
            return {"status": "error", "message": "请先停止当前转写再切换历史记录"}
        if self.storage is None:
            return {"status": "error", "message": "本地存储服务不可用"}
        session = self.storage.get_session(int(session_id))
        if session is None:
            return {"status": "error", "message": "未找到对应的历史记录"}
        self.transcript = list(session["segments"])
        self.partial_text = ""
        self.current_session_id = session["id"]
        self.current_session_title = session["title"]
        self.next_segment_id = (
            max((seg["segment_id"] for seg in self.transcript), default=-1) + 1
        )
        self.emit("transcript_snapshot", {
            "transcript": list(self.transcript),
            "partial": "",
            "session_id": self.current_session_id,
            "session_title": self.current_session_title,
            "summary": session.get("summary", ""),
            "summaries": session.get("summaries") or {},
        })
        return {"status": "success", "session": session}

    def update_segment_text(self, session_id, segment_id, text):
        """更新指定段落文本（用于在线修正错别字）。"""
        clean_text = (text or "").strip()
        if not clean_text:
            return {"status": "error", "message": "段落内容不能为空"}
        updated_memory = False
        if session_id is None or session_id == self.current_session_id:
            for item in self.transcript:
                if item.get("segment_id") == int(segment_id):
                    item["text"] = clean_text
                    updated_memory = True
                    break
        updated_db = False
        if self.storage is not None and session_id is not None:
            updated_db = self.storage.update_segment_text(int(session_id), int(segment_id), clean_text)
        if not updated_memory and not updated_db:
            return {"status": "error", "message": "未找到对应的转写段落"}
        self.emit("sessions_updated", {"session_id": session_id})
        return {"status": "success", "segment_id": int(segment_id), "text": clean_text}

    def transcribe_audio_file(self, data, filename):
        """
        离线转写上传的音视频文件（支持 wav/mp3/m4a/mp4/ogg/flac/webm 等）。
        """
        if not getattr(whisper_service, "is_ready", True):
            return {"status": "error", "message": "模型尚未加载完成，请稍后再试"}
        if not data:
            return {"status": "error", "message": "上传的文件为空"}
        if len(data) > MAX_UPLOAD_BYTES:
            return {"status": "error", "message": "文件过大，当前支持最大 200MB 的音视频文件"}

        clean_name = Path(filename or "audio.wav").name
        suffix = Path(clean_name).suffix.lower()
        if suffix and suffix not in ALLOWED_MEDIA_EXTENSIONS:
            return {"status": "error", "message": f"不支持的文件格式: {suffix}"}

        with self.state_lock:
            if self.running:
                return {"status": "error", "message": "请先停止实时录音，再导入音视频文件转写"}
            if self.file_transcribing:
                return {"status": "error", "message": "已有文件正在转写中，请稍候"}
            self.file_transcribing = True

        try:
            self.emit("file_progress", {"stage": "decoding", "percent": 5, "filename": clean_name})
            audio = decode_audio_bytes(data, clean_name, target_rate=SAMPLE_RATE)
            if audio.size == 0:
                return {"status": "error", "message": "音频文件没有有效音轨"}

            total_seconds = audio.size / SAMPLE_RATE
            title = Path(clean_name).stem or f"文件转写 {datetime.now().strftime('%m-%d %H:%M')}"

            self.transcript = []
            self.partial_text = ""
            self.next_segment_id = 0
            self.current_session_title = title
            if self.storage is not None:
                self.current_session_id = self.storage.create_session(
                    title=title,
                    source="file",
                    model=getattr(whisper_service, "model_name", ""),
                    language=self.current_language,
                )
            else:
                self.current_session_id = None

            self.emit("transcript_snapshot", {
                "transcript": [],
                "partial": "",
                "session_id": self.current_session_id,
                "session_title": self.current_session_title,
            })

            chunk_samples = 25 * SAMPLE_RATE
            total_chunks = max(1, (len(audio) + chunk_samples - 1) // chunk_samples)
            utterance = 0
            for chunk_idx in range(total_chunks):
                start_idx = chunk_idx * chunk_samples
                chunk = self.prepare_audio(audio[start_idx:start_idx + chunk_samples])
                offset_sec = start_idx / SAMPLE_RATE
                percent = min(95, 10 + int(85 * chunk_idx / total_chunks))
                self.emit("file_progress", {
                    "stage": "transcribing",
                    "percent": percent,
                    "filename": clean_name,
                })

                hotwords = _default_settings.get_hotwords() if _default_settings is not None else ""
                if hotwords:
                    try:
                        segments, _ = whisper_service.transcribe(chunk, self.current_language, hotwords=hotwords)
                    except TypeError:
                        segments, _ = whisper_service.transcribe(chunk, self.current_language)
                else:
                    segments, _ = whisper_service.transcribe(chunk, self.current_language)
                for seg in segments:
                    if seg.words:
                        word_objs = [
                            Word(w.get("word", ""), offset_sec + float(w["start"]), offset_sec + float(w["end"]))
                            for w in seg.words if w.get("word", "")
                        ]
                    elif seg.text.strip():
                        word_objs = [Word(seg.text, offset_sec + float(seg.start), offset_sec + float(seg.end))]
                    else:
                        continue
                    filtered = suppress_hallucinations(word_objs, final=True)
                    text = "".join(w.text for w in filtered).strip()
                    if not text:
                        continue
                    self._append_confirmed({
                        "text": text,
                        "start": filtered[0].start,
                        "end": filtered[-1].end,
                        "utterance": utterance,
                        "speaker": "",
                        "words": [{"text": w.text, "start": w.start, "end": w.end} for w in filtered],
                    })
                    utterance += 1

            self._persist_current_session(duration_seconds=round(total_seconds, 2))
            self.emit("file_progress", {"stage": "done", "percent": 100, "filename": clean_name})
            self.emit("sessions_updated", {"session_id": self.current_session_id})
            return {
                "status": "success",
                "message": f"已完成文件转写：{clean_name}",
                "session_id": self.current_session_id,
                "session_title": self.current_session_title,
                "segments": len(self.transcript),
                "duration_seconds": round(total_seconds, 2),
            }
        except Exception as exc:
            logger.exception("文件转写失败: %s", clean_name)
            self.emit("file_progress", {"stage": "error", "percent": 0, "filename": clean_name, "error": str(exc)})
            return {"status": "error", "message": f"文件转写失败: {exc}"}
        finally:
            with self.state_lock:
                self.file_transcribing = False

    def export_transcript(self, fmt="txt", session_id=None):
        """
        在内存中生成指定格式的转写导出内容，避免污染本地工作目录。
        """
        fmt = (fmt or "txt").lower().strip()
        if fmt not in EXPORT_FORMATS:
            return {"status": "error", "message": f"不支持的导出格式: {fmt}"}

        title = self.current_session_title or "WhisprRT 转写记录"
        model_name = getattr(whisper_service, "model_name", "unknown")
        language = self.current_language

        if session_id is not None and self.storage is not None:
            session = self.storage.get_session(int(session_id))
            if session is None:
                return {"status": "error", "message": "未找到对应的历史记录"}
            items = list(session["segments"])
            title = session["title"]
            model_name = session["model"] or model_name
            language = session["language"] or language
        else:
            items = list(self.transcript)

        if not items:
            return {"status": "no_text", "message": "没有可保存的内容"}

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        def _format_speaker_prefix(item):
            label = _speaker_display(item.get("speaker") if isinstance(item, dict) else "")
            return f"[{label}] " if label else ""

        if fmt == "txt":
            lines = []
            for item in items:
                if isinstance(item, dict):
                    lines.append(f"[{item['timestamp']}] {_format_speaker_prefix(item)}{item['text']}")
                else:
                    lines.append(str(item))
            return "\n".join(lines) + "\n", "text/plain; charset=utf-8", f"whisprrt_{stamp}.txt"

        if fmt == "md":
            header = [
                f"# {title}",
                "",
                f"- 导出时间: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
                f"- 模型: `{model_name}`",
                f"- 语言: `{language}`",
                "",
                "---",
                "",
            ]
            body = [
                f"- **`[{item['timestamp']}]`** {_format_speaker_prefix(item)}{item['text']}"
                if isinstance(item, dict) else f"- {item}"
                for item in items
            ]
            return "\n".join(header + body) + "\n", "text/markdown; charset=utf-8", f"whisprrt_{stamp}.md"

        if fmt == "srt":
            blocks = []
            for idx, item in enumerate(items, start=1):
                if isinstance(item, dict):
                    start_sec = float(item.get("start_seconds", _parse_hms_timestamp(item.get("timestamp", "00:00:00"))))
                    raw_end = item.get("end_seconds")
                    if raw_end is not None and float(raw_end) > start_sec:
                        end_sec = float(raw_end)
                    elif idx < len(items) and isinstance(items[idx], dict):
                        next_start = float(items[idx].get(
                            "start_seconds", _parse_hms_timestamp(items[idx].get("timestamp", "00:00:00"))
                        ))
                        end_sec = max(start_sec + 0.5, next_start)
                    else:
                        end_sec = start_sec + 2.0
                    text = f"{_format_speaker_prefix(item)}{item['text']}"
                else:
                    start_sec, end_sec, text = float((idx - 1) * 2), float(idx * 2), str(item)
                blocks.append(
                    f"{idx}\n{_format_srt_timestamp(start_sec)} --> {_format_srt_timestamp(end_sec)}\n{text}"
                )
            return "\n\n".join(blocks) + "\n", "application/x-subrip; charset=utf-8", f"whisprrt_{stamp}.srt"

        payload = {
            "title": title,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "model": model_name,
            "language": language,
            "segments": items,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "application/json; charset=utf-8", f"whisprrt_{stamp}.json"

    def set_language(self, language):
        """设置转写语言"""
        self.current_language = language
        return {"status": "success", "message": f"已切换到语言: {language}"}

    def set_display_mode(self, mode):
        """设置显示模式"""
        if mode not in ["segments", "transcript"]:
            return {"status": "error", "message": "不支持的显示模式"}

        self.display_mode = mode
        return {"status": "success", "message": f"已切换到{self.display_mode}模式"}


# 创建全局转写服务实例
transcription_service = TranscriptionService()
