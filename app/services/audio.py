"""
音频处理服务
"""
import sounddevice as sd
from app.core.logging import logger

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
    
    def create_input_stream(self, samplerate, channels, dtype, callback, blocksize, device="unset"):
        """
        创建音频输入流
        
        Args:
            samplerate: 采样率
            channels: 通道数
            dtype: 数据类型
            callback: 回调函数
            blocksize: 块大小
            
        Returns:
            InputStream: 音频输入流
        """
        if device == "unset":
            device = self.current_device
        try:
            if device is None:
                device_info = sd.query_devices(kind="input")
            else:
                device_info = sd.query_devices(device)
            logger.info(f"打开输入设备: {device_info['name']} (ID: {device if device is not None else 'default'})")
        except Exception as e:
            logger.error(f"读取输入设备名称失败: {str(e)}")

        return sd.InputStream(
            samplerate=samplerate, 
            channels=channels, 
            dtype=dtype,
            callback=callback, 
            blocksize=blocksize, 
            device=device
        )

# 创建全局音频服务实例
audio_service = AudioService()
