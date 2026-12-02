"""
语音转写服务
"""
import time
import queue
import threading
from collections import deque
from contextlib import ExitStack
import asyncio
import numpy as np
import re
from app.core.logging import logger
from app.config import (
    SAMPLE_RATE, BLOCK_SIZE, BUFFER_SECONDS, DEFAULT_LANGUAGE,
    ANTI_HALLUCINATION_CONFIG, HALLUCINATION_PATTERNS
)
from app.services.whisper import whisper_service
from app.services.audio import audio_service
from app.services.streaming import StreamingTranscriber
from app.services.vad import VoiceActivityDetector

class TranscriptionService:
    """语音转写服务类"""
    
    def __init__(self):
        """初始化转写服务"""
        self.q = queue.Queue()
        self.buffer = np.empty((0, 1), dtype='float32')
        self.transcript = []
        self.last_time = time.time()
        self.running = False
        self.current_language = DEFAULT_LANGUAGE
        self.connected_websockets = set()
        self.start_time = None  # 新增：记录录音开始时间
        self.display_mode = "segments"  # 显示模式
        self.continuous_text = ""  # 新增：用于存储连续显示的文本
        
        # 从配置文件加载反幻觉参数
        config = ANTI_HALLUCINATION_CONFIG
        self.energy_threshold = config["energy_threshold"]
        self.confidence_threshold = config["confidence_threshold"]
        self.silence_threshold = config["silence_threshold"]
        self.zcr_threshold = config["zcr_threshold"]
        self.hallucination_patterns = HALLUCINATION_PATTERNS
        self.loop = None
        self.mix_lock = threading.Condition()
        self.system_blocks = deque()
        self.system_enabled = False
        self.stop_requested = threading.Event()
        self.worker = None
        self.state_lock = threading.Lock()
        self.partial_text = ""
        self.session_id = 0
        self.next_segment_id = 0
        self.backlog_warned = False
        # 低于这个峰值的片段只是房间底噪，放大后会让模型产生固定幻觉
        self.speech_peak_floor = 0.02

    def to_mono(self, indata):
        """多声道取平均，得到一条波形"""
        audio = np.asarray(indata, dtype=np.float32)
        if audio.ndim == 1:
            return np.ascontiguousarray(audio)
        return np.mean(audio, axis=1).astype(np.float32)

    def microphone_callback(self, indata, frames, time_info, status):
        """Record capture timestamps so the worker can align the two inputs."""
        if status:
            logger.warning(f"麦克风状态异常: {status}")
        self.q.put((float(time_info.inputBufferAdcTime), self.to_mono(indata), time.monotonic()))

    def system_callback(self, indata, frames, time_info, status):
        """Buffer system audio by capture time, independently of inference."""
        if status:
            logger.warning(f"电脑音频状态异常: {status}")
        block = self.to_mono(indata)
        with self.mix_lock:
            self.system_blocks.append((float(time_info.inputBufferAdcTime), block))
            self.mix_lock.notify_all()

    def mix_audio(self, start, mic, arrived):
        if not self.system_enabled:
            return mic
        end = start + len(mic) / SAMPLE_RATE
        mixed = mic.copy()
        with self.mix_lock:
            # Give the other input callback a bounded chance to arrive. ADC
            # timestamps, not callback order, decide which samples overlap.
            deadline = arrived + 0.2
            while not self.stop_requested.is_set():
                if self.system_blocks:
                    last_start, last = self.system_blocks[-1]
                    if last_start + len(last) / SAMPLE_RATE >= end:
                        break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.mix_lock.wait(remaining)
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
                    mixed[mic_at:mic_at + count] += block[sys_at:sys_at + count]
                if block_end <= end:
                    self.system_blocks.popleft()
                else:
                    break
        return np.clip(mixed, -1.0, 1.0)
    
    def audio_callback(self, indata, frames, time_info, status):
        """
        音频数据回调函数，将捕获的音频数据放入队列
        
        Args:
            indata: 输入的音频数据
            frames: 帧数
            time_info: 时间信息
            status: 状态信息
        """
        if status:
            logger.warning(f"音频状态异常: {status}")
        self.q.put(indata.copy())
    
    async def broadcast_to_websockets(self, event_type, data):
        """
        向所有连接的WebSocket客户端广播消息
        
        Args:
            event_type: 事件类型
            data: 要发送的数据
        """
        for websocket in list(self.connected_websockets):
            try:
                await websocket.send_json({"event": event_type, "data": data})
            except Exception as e:
                logger.error(f"WebSocket发送消息失败: {str(e)}")

    def set_event_loop(self, loop):
        """记录服务器事件循环，供录音线程跨线程推送"""
        self.loop = loop

    def emit(self, event_type, data):
        """从录音线程把消息提交回服务器事件循环"""
        loop = self.loop
        if loop is None or not loop.is_running():
            logger.error(f"事件循环不可用，无法推送 {event_type}")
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

        Args:
            audio_data: 原始音频数据

        Returns:
            numpy.ndarray: float32 波形，范围 [-1, 1]
        """
        audio = np.nan_to_num(audio_data.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        return np.clip(audio, -1.0, 1.0)

    def is_silence(self, audio_data):
        """
        增强的静音检测：结合能量和零交叉率
        
        Args:
            audio_data: 音频数据
            
        Returns:
            bool: 是否为静音
        """
        if len(audio_data) == 0:
            return True
            
        # 计算音频能量
        energy = np.mean(np.abs(audio_data))
        
        # 计算零交叉率 (Zero Crossing Rate)
        zero_crossings = np.sum(np.abs(np.diff(audio_data > 0)))
        zcr = zero_crossings / max(len(audio_data) - 1, 1)
        
        # 计算频谱中心（简化版）
        fft = np.fft.fft(audio_data)
        magnitude = np.abs(fft)
        freqs = np.fft.fftfreq(len(audio_data), 1/SAMPLE_RATE)
        
        # 避免除零错误
        magnitude_sum = np.sum(magnitude[:len(magnitude)//2])
        if magnitude_sum > 0:
            spectral_centroid = np.sum(freqs[:len(freqs)//2] * magnitude[:len(magnitude)//2]) / magnitude_sum
        else:
            spectral_centroid = 0
        
        # 综合判断：低能量、低零交叉率且频谱中心异常
        is_silent = (energy < self.silence_threshold and 
                    zcr < self.zcr_threshold) or \
                   (energy < self.energy_threshold and spectral_centroid < 100)
        
        if is_silent:
            logger.debug(f"检测到静音: energy={energy:.4f}, zcr={zcr:.4f}, spectral_centroid={spectral_centroid:.2f}")
        
        return is_silent

    def contains_hallucination(self, text):
        """
        检测文本是否包含已知的幻觉内容
        
        Args:
            text: 要检测的文本
            
        Returns:
            bool: 是否包含幻觉内容
        """
        if not text or len(text.strip()) == 0:
            return False
            
        text_clean = text.strip()
        
        # 检查是否包含幻觉关键词模式
        for pattern in self.hallucination_patterns:
            if re.search(pattern, text_clean, re.IGNORECASE):
                logger.warning(f"检测到幻觉内容: '{text_clean}' 匹配模式: '{pattern}'")
                return True
        
        # 检查重复内容（连续重复的字符或词组）
        if len(text_clean) > 10:
            # 检查字符重复
            for i in range(len(text_clean) - 5):
                substr = text_clean[i:i+3]
                if text_clean.count(substr) > 3:
                    logger.warning(f"检测到重复内容: '{text_clean}' 重复片段: '{substr}'")
                    return True
        
        # 检查是否全是标点符号或特殊字符
        if re.match(r'^[^\w\s]*$', text_clean):
            logger.warning(f"检测到非语言内容: '{text_clean}'")
            return True
            
        return False

    def validate_transcription_quality(self, text, confidence):
        """
        验证转写结果的质量
        
        Args:
            text: 转写文本
            confidence: 置信度
            
        Returns:
            bool: 是否为高质量转写结果
        """
        if not text or len(text.strip()) == 0:
            return False
            
        # 置信度过低
        if confidence < self.confidence_threshold:
            logger.debug(f"置信度过低: {confidence:.3f} < {self.confidence_threshold}")
            return False
            
        # 包含幻觉内容
        if self.contains_hallucination(text):
            return False
            
        # 文本过短且置信度不是很高
        if len(text.strip()) < 3 and confidence < 0.8:
            logger.debug(f"文本过短且置信度不高: '{text}' confidence={confidence:.3f}")
            return False
            
        return True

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
        words = data.get("words") or [{"text": data["text"], "start": data["start"]}]
        raw = "".join(word["text"] for word in words)
        times = [word["start"] for word in words for _ in word["text"]]
        left = len(raw) - len(raw.lstrip())
        right = len(raw.rstrip())
        text, times = raw[left:right], times[left:right]
        if not text:
            return

        # Match the previous behavior for English words split between updates.
        previous = self.transcript[-1] if self.transcript else None
        if (previous and previous.get("utterance") == utterance
                and previous["text"][-1:].isascii() and previous["text"][-1:].isalnum()
                and text[:1].isascii() and text[:1].isalnum()):
            text, times = " " + text, [times[0]] + times

        touched = []
        closers = '”’」』》）)]'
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
                seconds = int(max(0, times[index]))
                stamp = f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
                previous = {"text": "", "timestamp": stamp, "utterance": utterance,
                            "segment_id": self.next_segment_id}
                self.next_segment_id += 1
                self.transcript.append(previous)
                touched.append((previous, False))
            elif not touched or touched[-1][0] is not previous:
                touched.append((previous, True))
            previous["text"] += char

        for item, replace in touched:
            self.emit("transcription", {**item, "replace": replace})

    def listen_loop(self):
        """Capture continuously, then drain all captured audio before stopping."""
        logger.info("开始语音转写线程")

        def transcribe(audio):
            previous_device = whisper_service.device
            result = whisper_service.transcribe(self.prepare_audio(audio), self.current_language)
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
                    try:
                        start, mic, arrived = self.q.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    engine.feed(self.mix_audio(start, mic, arrived), defer=not self.q.empty())
            # Streams are closed, so no new capture can race the drain.
            while True:
                try:
                    start, mic, arrived = self.q.get_nowait()
                except queue.Empty:
                    break
                engine.feed(self.mix_audio(start, mic, arrived), defer=True)
            engine.finish()
        except Exception as exc:
            failed = True
            logger.exception("流式转写失败")
            self.emit("error", {"message": f"转写中断，未确认的音频可能未保存: {exc}"})
        finally:
            with self.state_lock:
                self.running = False
                self.system_enabled = False
            self.emit("status", {"status": "failed" if failed else "stopped"})
            logger.info("语音转写线程已停止")

    def start(self):
        with self.state_lock:
            if self.running:
                return {"status": "already_started"}
            self.q = queue.Queue()
            with self.mix_lock:
                self.system_blocks.clear()
            self.stop_requested.clear()
            self.running = True
            self.transcript = []
            self.next_segment_id = 0
            self.partial_text = ""
            self.backlog_warned = False
            self.session_id += 1
            self.start_time = time.time()
            self.worker = threading.Thread(target=self.listen_loop, daemon=True)
            self.worker.start()
        return {"status": "started"}

    def stop(self):
        with self.state_lock:
            if not self.running:
                return {"status": "already_stopped"}
            self.stop_requested.set()
        with self.mix_lock:
            self.mix_lock.notify_all()
        return {"status": "stopping"}

    def clear(self):
        """
        清空转写记录
        
        Returns:
            dict: 操作状态
        """
        if self.running:
            return {"status": "error", "message": "请先停止转写，等待收尾完成后再清空"}
        self.transcript = []
        self.partial_text = ""
        self.continuous_text = ""  # 清空连续文本
        logger.info("清空转写记录")
        return {"status": "cleared"}
    
    def save(self, file_path='transcript_output.txt'):
        """
        保存转写结果为文本文件
        
        Args:
            file_path: 保存的文件路径
            
        Returns:
            str: 文件路径或错误信息
        """
        if self.transcript:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    for item in self.transcript:
                        if isinstance(item, dict):
                            # 只保存时间戳和文本，不保存置信度
                            f.write(f"[{item['timestamp']}] {item['text']}\n")
                        else:
                            f.write(f"{item}\n")
                logger.info(f"转写结果已保存到: {file_path}")
                return file_path
            except Exception as e:
                logger.error(f"保存文件失败: {str(e)}")
                return {"status": "error", "message": f"保存失败: {str(e)}"}
        return {"status": "no_text"}
    
    def set_language(self, language):
        """
        设置转写语言
        
        Args:
            language: 语言代码
            
        Returns:
            dict: 操作状态和消息
        """
        self.current_language = language
        return {"status": "success", "message": f"已切换到语言: {language}"}

    def set_display_mode(self, mode):
        """
        设置显示模式
        
        Args:
            mode: 显示模式 ("segments" 或 "transcript")
            
        Returns:
            dict: 操作状态和消息
        """
        if mode not in ["segments", "transcript"]:
            return {"status": "error", "message": "不支持的显示模式"}
        
        self.display_mode = mode
        return {"status": "success", "message": f"已切换到{self.display_mode}模式"}

# 创建全局转写服务实例
transcription_service = TranscriptionService()
