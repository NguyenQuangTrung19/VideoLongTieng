"""
Pipeline Worker - QThread for running the dubbing pipeline in the background.
Captures stdout to emit log signals, parses step transitions for progress updates.
"""

import io
import sys
import traceback
from typing import Dict, Any

from PyQt6.QtCore import QThread, pyqtSignal

from video_long_tieng.transcriber import VideoLongTieng
from video_long_tieng.pipeline import DubbingPipeline, ManualTranslationRequired


class LogCapture(io.TextIOBase):
    """
    Custom stream that captures stdout/stderr writes and emits them via a signal.
    Thread-safe for use in QThread workers.
    """

    def __init__(self, signal):
        super().__init__()
        self._signal = signal

    def write(self, text: str) -> int:
        if text and text.strip():
            self._signal.emit(text.rstrip("\n"))
        return len(text) if text else 0

    def flush(self):
        pass


class PipelineWorker(QThread):
    """
    Background worker that executes the full dubbing pipeline.

    Decomposes the pipeline into 4 explicit steps and emits progress
    signals between each step. Captures all stdout/stderr for the log console.

    Signals:
        step_started(int): Fired when a step begins (0-3).
        step_finished(int): Fired when a step completes (0-3).
        log_message(str): Captured log text from the pipeline.
        pipeline_finished(dict): Fired on success with result paths.
        pipeline_cancelled(): Fired when the pipeline stopped due to user cancel.
        pipeline_error(str): Fired on failure with error message.
    """

    step_started = pyqtSignal(int)
    step_finished = pyqtSignal(int)
    log_message = pyqtSignal(str)
    pipeline_finished = pyqtSignal(dict)
    pipeline_cancelled = pyqtSignal()
    pipeline_error = pyqtSignal(str)
    # (đường dẫn prompt, số câu cần dịch) — pipeline dừng chờ bản dịch thủ công
    manual_translation_required = pyqtSignal(str, int)

    def __init__(self, config: Dict[str, Any], parent=None):
        """
        Initialize the pipeline worker.

        Args:
            config: Dictionary containing all pipeline configuration:
                - input_video (str): Path to input video
                - output_video (str): Path to output video
                - whisper_model (str): Whisper model name
                - language (str|None): Source language
                - voice (str|None): TTS voice name
                - ref_audio (str|None): Reference audio for voice cloning
                - speed (float): Speech speed multiplier
                - auto_fit (bool): Auto-adjust speed to fit timestamps
                - max_fit_speed (float|None): Upper bound on the auto_fit stretch
                - temperature (float): VieNeu sampling temperature
                - emotion (str): 'natural' or 'storytelling' (cloned voices only)
                - keep_background (bool): Keep & duck original music under the voice
                - duck_db (float): dB to lower the background by under speech
                - bg_gain_db (float): Constant gain on the whole background
                - translate_engine (str): 'gemini' or 'manual'
                - translate_style (str): Translation style
                - gemini_api_key (str|None): Gemini API key
                - translation_file (str|None): Manual translation file
                - export_srt (bool): Whether to export SRT
                - keep_temp (bool): Keep intermediate files
                - device (str|None): 'cuda' or 'cpu'
                - visual (dict|None): Vị trí phụ đề & logo overlay
                  (từ VisualEditorDialog, khớp VisualConfig.from_dict)
        """
        super().__init__(parent)
        self.config = config
        self._cancelled = False

    def cancel(self):
        """Request pipeline cancellation. Checked between steps and inside
        the translate/TTS loops, so it takes effect within seconds instead of
        waiting for the whole step to finish."""
        self._cancelled = True

    def run(self):
        """Execute the 4-step pipeline with progress signals."""
        # Redirect stdout/stderr to capture log messages
        log_stream = LogCapture(self.log_message)
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = log_stream
        sys.stderr = log_stream

        try:
            results = self._run_pipeline()
            if self._cancelled:
                # Không emit finished/error thì UI sẽ kẹt ở trạng thái
                # "đang xử lý" mãi — phải báo cho dub_page reset lại.
                self.pipeline_cancelled.emit()
            else:
                self.pipeline_finished.emit(results)
        except ManualTranslationRequired as e:
            # Không phải lỗi: pipeline đang chờ người dùng nạp bản dịch.
            self.manual_translation_required.emit(e.prompt_path, e.segment_count)
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)}\n{traceback.format_exc()}"
            self.pipeline_error.emit(error_msg)
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    def _run_pipeline(self) -> Dict[str, str]:
        """
        Run the dubbing pipeline via the shared DubbingPipeline.

        All workflow logic (4 steps, resume from cache, work-dir cleanup) lives
        in DubbingPipeline.dub_video — the single source of truth shared with the
        CLI. This worker only wires the pipeline's progress/cancel callbacks to
        Qt signals and lets stdout be captured for the log console.
        """
        cfg = self.config

        pipeline = DubbingPipeline(
            whisper_model=cfg.get("whisper_model", "base"),
            voice=cfg.get("voice"),
            ref_audio=cfg.get("ref_audio"),
            device=cfg.get("device"),
            speed=cfg.get("speed", 1.0),
            auto_fit=cfg.get("auto_fit", True),
            max_fit_speed=cfg.get("max_fit_speed", 1.25),
            temperature=cfg.get("temperature", 0.8),
            emotion=cfg.get("emotion", "natural"),
            keep_background=cfg.get("keep_background", True),
            duck_db=cfg.get("duck_db", 10.0),
            bg_gain_db=cfg.get("bg_gain_db", 0.0),
            voice_gain_db=cfg.get("voice_gain_db", 0.0),
            translate_engine=cfg.get("translate_engine", "gemini"),
            translate_style=cfg.get("translate_style", "review"),
            gemini_api_key=cfg.get("gemini_api_key"),
            gemini_api_keys=cfg.get("gemini_api_keys"),
            tts_engine=cfg.get("tts_engine", "vieneu"),
            ausync_api_key=cfg.get("ausync_api_key"),
            ausync_voice_id=cfg.get("ausync_voice_id"),
            ausync_model=cfg.get("ausync_model", "fast"),
            transcribe_source=cfg.get("transcribe_source", "whisper"),
            ocr_lang=cfg.get("ocr_lang", "ch"),
            ocr_sample_fps=cfg.get("ocr_sample_fps", 3.0),
            ocr_crop_top=cfg.get("ocr_crop_top", 0.72),
            ocr_crop_bottom=cfg.get("ocr_crop_bottom", 1.0),
        )

        return pipeline.dub_video(
            input_video=cfg["input_video"],
            output_video=cfg["output_video"],
            translation_file=cfg.get("translation_file"),
            transcript_srt=cfg.get("transcript_srt"),
            language=cfg.get("language"),
            keep_intermediate=cfg.get("keep_temp", False),
            export_srt=cfg.get("export_srt", True),
            burn_subs=cfg.get("burn_subs", True),
            visual=cfg.get("visual"),
            resume=True,
            verbose=True,
            on_step_start=self.step_started.emit,
            on_step_finish=self.step_finished.emit,
            should_cancel=lambda: self._cancelled,
        )


class SubtitleWorker(QThread):
    """
    Background worker for subtitle-only generation.

    Signals:
        log_message(str): Captured log text.
        finished_signal(str): Output file path on success.
        error_signal(str): Error message on failure.
    """

    log_message = pyqtSignal(str)
    finished_signal = pyqtSignal(str)
    error_signal = pyqtSignal(str)

    def __init__(self, config: Dict[str, Any], parent=None):
        """
        Args:
            config: Dictionary with keys:
                - input_path (str)
                - output_path (str)
                - model (str): Whisper model
                - language (str|None)
                - format (str): 'srt', 'vtt', or 'txt'
                - device (str|None)
        """
        super().__init__(parent)
        self.config = config

    def run(self):
        log_stream = LogCapture(self.log_message)
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = log_stream
        sys.stderr = log_stream

        try:
            cfg = self.config
            vlt = VideoLongTieng(
                model=cfg.get("model", "base"),
                device=cfg.get("device"),
            )
            result_path = vlt.process_file(
                input_path=cfg["input_path"],
                output_path=cfg["output_path"],
                output_format=cfg.get("format", "srt"),
                language=cfg.get("language"),
            )
            self.finished_signal.emit(result_path)
        except Exception as e:
            self.error_signal.emit(str(e))
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
