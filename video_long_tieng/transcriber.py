"""
Transcriber module - Core logic for speech recognition using Whisper.
Handles model loading, audio transcription, and translation.
"""

import os
import whisper
from tqdm import tqdm
from typing import Optional, Dict, Any, List

from video_long_tieng.subtitle import SubtitleExporter
from video_long_tieng.utils import validate_file, get_audio_duration, ensure_dir


class VideoLongTieng:
    """
    Main class for video/audio transcription and translation using Whisper.

    Usage:
        vlt = VideoLongTieng(model="medium")
        result = vlt.transcribe("video.mp4")
        vlt.export_srt(result, "output.srt")
    """

    # Available Whisper models
    AVAILABLE_MODELS = ["tiny", "base", "small", "medium", "large", "large-v2", "large-v3"]

    def __init__(self, model: str = "base", device: Optional[str] = None, download_root: Optional[str] = None):
        """
        Initialize VideoLongTieng with a Whisper model.

        Args:
            model: Whisper model name (tiny, base, small, medium, large, large-v2, large-v3)
            device: Device to use ('cuda' or 'cpu'). Auto-detected if None.
            download_root: Directory to download model files. Default is ~/.cache/whisper
        """
        if model not in self.AVAILABLE_MODELS:
            raise ValueError(
                f"Model '{model}' không hợp lệ. Chọn một trong: {', '.join(self.AVAILABLE_MODELS)}"
            )

        self.model_name = model
        self.device = device
        self._model = None
        self._download_root = download_root
        self._exporter = SubtitleExporter()

    @property
    def model(self):
        """Lazy load Whisper model on first use."""
        if self._model is None:
            print(f"⏳ Đang tải model '{self.model_name}'...")
            self._model = whisper.load_model(
                self.model_name,
                device=self.device,
                download_root=self._download_root
            )
            print(f"✅ Model '{self.model_name}' đã sẵn sàng!")
        return self._model

    def transcribe(
        self,
        audio_path: str,
        language: Optional[str] = None,
        verbose: bool = True,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Transcribe audio/video file to text with timestamps.

        Args:
            audio_path: Path to audio/video file
            language: Language code (e.g., 'vi', 'en', 'ja'). Auto-detected if None.
            verbose: Whether to print progress
            **kwargs: Additional arguments passed to whisper.transcribe()

        Returns:
            Dictionary containing:
                - 'text': Full transcription text
                - 'segments': List of segments with start, end, text
                - 'language': Detected language
        """
        validate_file(audio_path)

        if verbose:
            print(f"🎙️ Đang xử lý: {os.path.basename(audio_path)}")
            if language:
                print(f"📌 Ngôn ngữ: {language}")
            else:
                print("🔍 Đang tự động nhận diện ngôn ngữ...")

        # Mặc định bền hơn với video có nhạc nền / clip phim xen kẽ. Whisper
        # gốc hay "nhảy cóc" bỏ nguyên một đoạn dài khi thoại bị nhạc lấn (xem
        # các vệt trống 20-30s trong SRT của video review phim):
        #   - condition_on_previous_text=False: một chunk lỗi không kéo theo cả
        #     chuỗi sau đó trượt/lặp — nguyên nhân chính gây rơi đoạn dài.
        #   - no_speech_threshold cao: bớt hung hăng gán "im lặng" cho đoạn có
        #     nhạc nền, giữ lại phần thoại thật.
        #   - logprob_threshold thấp hơn: chấp nhận segment độ tin cậy thấp thay
        #     vì vứt bỏ.
        #   - temperature fallback: khi decode câu bị kẹt, tự hạ nhiệt thử lại
        #     thay vì bỏ qua.
        # Caller override được mọi khóa qua kwargs (kwargs thắng).
        transcribe_opts = {
            "condition_on_previous_text": False,
            "no_speech_threshold": 0.9,
            "logprob_threshold": -1.5,
            "compression_ratio_threshold": 2.4,
            "temperature": (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
        }
        transcribe_opts.update(kwargs)

        result = self.model.transcribe(
            audio_path,
            language=language,
            task="transcribe",
            verbose=verbose,
            **transcribe_opts
        )

        if verbose:
            print(f"✅ Hoàn tất! Phát hiện ngôn ngữ: {result.get('language', 'N/A')}")
            print(f"📊 Tổng số segment: {len(result.get('segments', []))}")

        return result

    def translate(
        self,
        audio_path: str,
        verbose: bool = True,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Translate audio/video to English text with timestamps.
        Whisper's built-in translation always translates to English.

        Args:
            audio_path: Path to audio/video file
            verbose: Whether to print progress
            **kwargs: Additional arguments passed to whisper.transcribe()

        Returns:
            Dictionary containing translated text and segments
        """
        validate_file(audio_path)

        if verbose:
            print(f"🌐 Đang dịch: {os.path.basename(audio_path)} → English")

        # Cùng bộ mặc định chống "nhảy cóc" như transcribe() (xem chú thích ở
        # đó). Caller override được qua kwargs.
        translate_opts = {
            "condition_on_previous_text": False,
            "no_speech_threshold": 0.9,
            "logprob_threshold": -1.5,
            "compression_ratio_threshold": 2.4,
            "temperature": (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
        }
        translate_opts.update(kwargs)

        result = self.model.transcribe(
            audio_path,
            task="translate",
            verbose=verbose,
            **translate_opts
        )

        if verbose:
            print(f"✅ Hoàn tất dịch! Ngôn ngữ gốc: {result.get('language', 'N/A')}")

        return result

    def export_srt(self, result: Dict[str, Any], output_path: str) -> str:
        """
        Export transcription result to SRT format.

        Args:
            result: Transcription result from transcribe() or translate()
            output_path: Path to save the SRT file

        Returns:
            Path to the saved SRT file
        """
        ensure_dir(os.path.dirname(output_path))
        self._exporter.to_srt(result["segments"], output_path)
        print(f"💾 Đã lưu SRT: {output_path}")
        return output_path

    def export_vtt(self, result: Dict[str, Any], output_path: str) -> str:
        """
        Export transcription result to WebVTT format.

        Args:
            result: Transcription result from transcribe() or translate()
            output_path: Path to save the VTT file

        Returns:
            Path to the saved VTT file
        """
        ensure_dir(os.path.dirname(output_path))
        self._exporter.to_vtt(result["segments"], output_path)
        print(f"💾 Đã lưu VTT: {output_path}")
        return output_path

    def export_txt(self, result: Dict[str, Any], output_path: str) -> str:
        """
        Export transcription result to plain text.

        Args:
            result: Transcription result from transcribe() or translate()
            output_path: Path to save the text file

        Returns:
            Path to the saved text file
        """
        ensure_dir(os.path.dirname(output_path))
        self._exporter.to_txt(result["text"], output_path)
        print(f"💾 Đã lưu TXT: {output_path}")
        return output_path

    def process_file(
        self,
        input_path: str,
        output_path: Optional[str] = None,
        output_format: str = "srt",
        task: str = "transcribe",
        language: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        Process a single file: transcribe/translate and export.

        Args:
            input_path: Path to input audio/video file
            output_path: Path to output file. Auto-generated if None.
            output_format: Output format ('srt', 'vtt', 'txt')
            task: Task type ('transcribe' or 'translate')
            language: Language code for transcription
            **kwargs: Additional Whisper arguments

        Returns:
            Path to the saved output file
        """
        # Auto-generate output path if not provided
        if output_path is None:
            base_name = os.path.splitext(os.path.basename(input_path))[0]
            output_path = os.path.join("output", f"{base_name}.{output_format}")

        # Transcribe or translate
        if task == "translate":
            result = self.translate(input_path, **kwargs)
        else:
            result = self.transcribe(input_path, language=language, **kwargs)

        # Export based on format
        export_methods = {
            "srt": self.export_srt,
            "vtt": self.export_vtt,
            "txt": self.export_txt,
        }

        if output_format not in export_methods:
            raise ValueError(f"Format '{output_format}' không hợp lệ. Chọn: {', '.join(export_methods.keys())}")

        return export_methods[output_format](result, output_path)

    def process_directory(
        self,
        input_dir: str,
        output_dir: str = "output",
        output_format: str = "srt",
        task: str = "transcribe",
        language: Optional[str] = None,
        extensions: Optional[List[str]] = None,
        **kwargs
    ) -> List[str]:
        """
        Process all audio/video files in a directory.

        Args:
            input_dir: Directory containing input files
            output_dir: Directory to save output files
            output_format: Output format ('srt', 'vtt', 'txt')
            task: Task type ('transcribe' or 'translate')
            language: Language code for transcription
            extensions: List of file extensions to process. Default: common audio/video formats.
            **kwargs: Additional Whisper arguments

        Returns:
            List of paths to saved output files
        """
        if extensions is None:
            extensions = [".mp4", ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".webm", ".avi", ".mkv"]

        if not os.path.isdir(input_dir):
            raise FileNotFoundError(f"Thư mục không tồn tại: {input_dir}")

        ensure_dir(output_dir)

        # Collect files
        files = []
        for filename in sorted(os.listdir(input_dir)):
            if any(filename.lower().endswith(ext) for ext in extensions):
                files.append(os.path.join(input_dir, filename))

        if not files:
            print(f"⚠️ Không tìm thấy file audio/video trong: {input_dir}")
            return []

        print(f"📂 Tìm thấy {len(files)} file cần xử lý")

        output_paths = []
        for filepath in tqdm(files, desc="Đang xử lý", unit="file"):
            base_name = os.path.splitext(os.path.basename(filepath))[0]
            output_path = os.path.join(output_dir, f"{base_name}.{output_format}")

            try:
                result_path = self.process_file(
                    filepath, output_path, output_format, task, language, **kwargs
                )
                output_paths.append(result_path)
            except Exception as e:
                print(f"❌ Lỗi khi xử lý {filepath}: {e}")

        print(f"\n🎉 Hoàn tất! Đã xử lý {len(output_paths)}/{len(files)} file")
        return output_paths
