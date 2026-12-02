"""
音频处理服务
"""
import numpy as np
import sounddevice as sd
from app.core.logging import logger


def resample_audio(indata, source_rate, target_rate):
    """线性重采样，兼容不支持 16kHz 原生采样的外接声卡或虚拟设备。"""
    audio = np.asarray(indata, dtype=np.float32)
    if source_rate == target_rate or audio.shape[0] == 0:
        return audio
    ratio = float(target_rate) / float(source_rate)
    out_frames = max(1, int(round(audio.shape[0] * ratio)))
    src_x = np.linspace(0.0, 1.0, num=audio.shape[0], endpoint=False)
    dst_x = np.linspace(0.0, 1.0, num=out_frames, endpoint=False)
    if audio.ndim == 1:
        return np.interp(dst_x, src_x, audio).astype(np.float32)
    channels = [np.interp(dst_x, src_x, audio[:, ch]) for ch in range(audio.shape[1])]
    return np.stack(channels, axis=1).astype(np.float32)


class AudioService:
    """音频服务类"""

    VIRTUAL_DEVICE_MARKERS = (
        "blackhole",
        "soundflower",
        "loopback",
        "vb-audio",
        "vb-cable",
        "ishot",
        "iflyrec",
        "内录",
        "虚拟",
    )
    
    def __init__(self):
        """初始化音频服务"""
        self.current_device = None
        self.system_device = None
        self.use_real_microphone_if_default_is_virtual()
        self.system_device = self.find_loopback_device()

    def is_virtual_device(self, name):
        """虚拟声卡和内录设备没有麦克风信号"""
        lowered = name.lower()
        return any(marker in lowered or marker in name for marker in self.VIRTUAL_DEVICE_MARKERS)

    def use_real_microphone_if_default_is_virtual(self):
        """系统默认输入是内录或虚拟声卡时，改用真实麦克风"""
        try:
            default_device = sd.query_devices(kind="input")
        except Exception as e:
            logger.error(f"读取默认输入设备失败: {str(e)}")
            return

        if not self.is_virtual_device(default_device["name"]):
            return

        fallback = None
        for index, device in enumerate(sd.query_devices()):
            if device["max_input_channels"] <= 0:
                continue
            if self.is_virtual_device(device["name"]):
                continue
            if fallback is None:
                fallback = (index, device["name"])
            if "MacBook" in device["name"]:
                fallback = (index, device["name"])
                break

        if fallback is None:
            return

        self.current_device = fallback[0]
        logger.info(
            f"系统默认输入是 {default_device['name']}，改用 {fallback[1]} (ID: {fallback[0]})"
        )

    def find_loopback_device(self):
        """优先用 BlackHole 采集电脑正在播放的声音"""
        fallback = None
        for index, device in enumerate(sd.query_devices()):
            if device["max_input_channels"] <= 0:
                continue
            if not self.is_virtual_device(device["name"]):
                continue
            if "blackhole" in device["name"].lower():
                logger.info(f"电脑音频使用 {device['name']} (ID: {index})")
                return index
            if fallback is None:
                fallback = index
        if fallback is not None:
            name = sd.query_devices(fallback)["name"]
            logger.info(f"电脑音频使用 {name} (ID: {fallback})")
        return fallback
    
    def get_devices(self):
        """
        获取系统上所有可用的音频输入设备
        
        Returns:
            dict: 包含所有可用音频设备的信息
        """
        try:
            devices = sd.query_devices()
            input_devices = []
            
            for i, device in enumerate(devices):
                # 只添加输入设备或双向设备
                if device['max_input_channels'] > 0:
                    input_devices.append({
                        'id': i,
                        'name': device['name'],
                        'channels': device['max_input_channels'],
                        'default': device.get('default_input', False),
                        'virtual': self.is_virtual_device(device['name']),
                    })
            
            # 找出默认设备
            default_device = None
            try:
                default_device = sd.query_devices(kind='input')
                default_id = default_device['index'] if 'index' in default_device else None
            except:
                default_id = None
                
            output_name = ""
            try:
                output_name = sd.query_devices(kind="output")["name"]
            except Exception:
                output_name = ""

            return {
                "devices": input_devices,
                "default": default_id,
                "microphone": self.current_device,
                "system": self.system_device,
                "output_name": output_name,
            }
        except Exception as e:
            logger.error(f"获取音频设备失败: {str(e)}")
            return {"status": "error", "message": f"获取音频设备失败: {str(e)}"}
    
    def select_device(self, device_id):
        """
        选择要使用的音频输入设备
        
        Args:
            device_id: 设备ID
        
        Returns:
            dict: 操作状态和消息
        """
        try:
            # 如果设备ID为"default"或空，则使用系统默认设备
            if device_id == "default" or not device_id:
                self.current_device = None
                logger.info("已选择系统默认音频设备")
                return {"status": "success", "message": "已选择系统默认音频设备"}
            
            # 否则尝试使用指定的设备ID
            device_id = int(device_id)
            devices = sd.query_devices()
            
            if device_id >= len(devices) or device_id < 0:
                return {"status": "error", "message": f"无效的设备ID: {device_id}"}
            
            device = devices[device_id]
            if device['max_input_channels'] <= 0:
                return {"status": "error", "message": f"选择的设备不支持音频输入: {device['name']}"}
            
            self.current_device = device_id
            logger.info(f"已选择音频设备: {device['name']} (ID: {device_id})")
            return {"status": "success", "message": f"已选择音频设备: {device['name']}"}
        except Exception as e:
            logger.error(f"选择音频设备失败: {str(e)}")
            return {"status": "error", "message": f"选择音频设备失败: {str(e)}"}

    def select_system_device(self, device_id):
        """选择电脑音频的回环设备，传 off 表示只转写麦克风"""
        try:
            if device_id in ("off", "none", "", None):
                self.system_device = None
                logger.info("已关闭电脑音频")
                return {"status": "success", "message": "已关闭电脑音频，只转写麦克风"}

            device_id = int(device_id)
            devices = sd.query_devices()
            if device_id >= len(devices) or device_id < 0:
                return {"status": "error", "message": f"无效的设备ID: {device_id}"}
            device = devices[device_id]
            if device["max_input_channels"] <= 0:
                return {"status": "error", "message": f"选择的设备不支持音频输入: {device['name']}"}

            self.system_device = device_id
            logger.info(f"已选择电脑音频: {device['name']} (ID: {device_id})")
            return {"status": "success", "message": f"已选择电脑音频: {device['name']}"}
        except Exception as e:
            logger.error(f"选择电脑音频失败: {str(e)}")
            return {"status": "error", "message": f"选择电脑音频失败: {str(e)}"}

    def capture_channels(self, device_id, preferred):
        """回环设备只取前两个声道，避免把 64 声道里的静音声道平均进来"""
        if device_id is None:
            info = sd.query_devices(kind="input")
        else:
            info = sd.query_devices(device_id)
        available = int(info["max_input_channels"])
        return max(1, min(preferred, available))
    
    def refresh_devices(self):
        """刷新系统音频设备列表（用于热插拔耳机/麦克风）。"""
        try:
            if hasattr(sd, "_terminate") and hasattr(sd, "_initialize"):
                sd._terminate()
                sd._initialize()
            # 确认之前选中的设备 ID 仍然合法
            devices = sd.query_devices()
            if self.current_device is not None and (
                self.current_device >= len(devices) or devices[self.current_device]["max_input_channels"] <= 0
            ):
                self.current_device = None
                self.use_real_microphone_if_default_is_virtual()
            if self.system_device is not None and (
                self.system_device >= len(devices) or devices[self.system_device]["max_input_channels"] <= 0
            ):
                self.system_device = self.find_loopback_device()
        except Exception as exc:
            logger.warning("刷新音频设备状态失败，直接重新查询: %s", exc)
        return self.get_devices()

    def create_input_stream(self, samplerate, channels, dtype, callback, blocksize, device="unset"):
        """
        创建音频输入流；当硬件不支持目标采样率时自动回退到设备默认采样率并重采样。
        
        Args:
            samplerate: 目标采样率
            channels: 通道数
            dtype: 数据类型
            callback: 回调函数
            blocksize: 目标块大小
            device: 设备ID
            
        Returns:
            InputStream: 音频输入流
        """
        if device == "unset":
            device = self.current_device
        device_info = None
        try:
            if device is None:
                device_info = sd.query_devices(kind="input")
            else:
                device_info = sd.query_devices(device)
            logger.info(f"打开输入设备: {device_info['name']} (ID: {device if device is not None else 'default'})")
        except Exception as e:
            logger.error(f"读取输入设备名称失败: {str(e)}")

        try:
            return sd.InputStream(
                samplerate=samplerate,
                channels=channels,
                dtype=dtype,
                callback=callback,
                blocksize=blocksize,
                device=device,
            )
        except Exception as exc:
            native_rate = None
            if isinstance(device_info, dict):
                raw_rate = device_info.get("default_samplerate")
                if raw_rate:
                    native_rate = int(round(float(raw_rate)))
            if not native_rate or native_rate == samplerate:
                raise
            logger.warning(
                "设备不支持 %dHz 采样率（%s），自动回退到 %dHz 并实时重采样",
                samplerate, exc, native_rate,
            )
            native_blocksize = max(1, int(round(blocksize * native_rate / samplerate)))

            def resampled_callback(indata, frames, time_info, status):
                converted = resample_audio(indata, native_rate, samplerate)
                callback(converted, len(converted), time_info, status)

            return sd.InputStream(
                samplerate=native_rate,
                channels=channels,
                dtype=dtype,
                callback=resampled_callback,
                blocksize=native_blocksize,
                device=device,
            )

# 创建全局音频服务实例
audio_service = AudioService()
