"""
VideoLongTieng - Công cụ lồng tiếng (dubbing) cho video
sử dụng OpenAI Whisper + VieNeu-TTS.

Pipeline: Video → Whisper (STT) → Dịch thuật → VieNeu-TTS → Video lồng tiếng
"""

from video_long_tieng.transcriber import VideoLongTieng
from video_long_tieng.pipeline import DubbingPipeline, ManualTranslationRequired
from video_long_tieng.tts import VoiceGenerator
from video_long_tieng.translator import Translator, TranslationQuotaExhausted
from video_long_tieng.mixer import VideoMixer
from video_long_tieng.visual import VisualConfig, SubtitleVisual, LogoVisual

__version__ = "2.1.0"
__all__ = [
    "VideoLongTieng",
    "DubbingPipeline",
    "ManualTranslationRequired",
    "VoiceGenerator",
    "Translator",
    "TranslationQuotaExhausted",
    "VideoMixer",
    "VisualConfig",
    "SubtitleVisual",
    "LogoVisual",
]
