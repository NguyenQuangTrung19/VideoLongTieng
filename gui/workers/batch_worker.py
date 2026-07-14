"""
Batch Worker - QThread for processing multiple videos sequentially.
Wraps PipelineWorker logic for each video in a folder.
"""

import os
import sys
import traceback
from typing import Dict, Any, List

from PyQt6.QtCore import QThread, pyqtSignal

from gui.workers.pipeline_worker import LogCapture
from video_long_tieng.pipeline import ManualTranslationRequired


# Supported video extensions for batch scanning
VIDEO_EXTENSIONS = {'.mp4', '.mkv', '.avi', '.mov', '.webm', '.flv', '.wmv'}


def scan_video_files(folder: str) -> List[str]:
    """
    Scan a folder for video files (non-recursive).

    Args:
        folder: Path to the folder to scan.

    Returns:
        Sorted list of absolute paths to video files.
    """
    files = []
    for fname in os.listdir(folder):
        ext = os.path.splitext(fname)[1].lower()
        if ext in VIDEO_EXTENSIONS:
            files.append(os.path.join(folder, fname))
    files.sort()
    return files


class BatchWorker(QThread):
    """
    Background worker that processes multiple videos sequentially.

    For each video, runs the full 4-step dubbing pipeline.
    Emits per-video progress and overall batch progress.

    Signals:
        batch_progress(int, int, str): (current_index, total, video_name)
        step_started(int): Pipeline step started (0-3)
        step_finished(int): Pipeline step completed (0-3)
        log_message(str): Log text from the pipeline.
        video_finished(str, dict): (video_path, results) per-video success.
        video_error(str, str): (video_path, error_msg) per-video error.
        batch_finished(int, int): (success_count, total) batch complete.
    """

    batch_progress = pyqtSignal(int, int, str)  # current, total, filename
    step_started = pyqtSignal(int)
    step_finished = pyqtSignal(int)
    log_message = pyqtSignal(str)
    video_finished = pyqtSignal(str, dict)
    video_error = pyqtSignal(str, str)
    batch_finished = pyqtSignal(int, int)  # success_count, total

    def __init__(self, video_files: List[str], base_config: Dict[str, Any],
                 output_folder: str, parent=None):
        """
        Args:
            video_files: List of video file paths to process.
            base_config: Base pipeline config (without input/output paths).
            output_folder: Folder to save all dubbed outputs.
        """
        super().__init__(parent)
        self.video_files = video_files
        self.base_config = base_config
        self.output_folder = output_folder
        self._cancelled = False

    def cancel(self):
        """Request batch cancellation. Checked between videos, between steps,
        and inside the translate/TTS loops (takes effect within seconds)."""
        self._cancelled = True

    def run(self):
        """Process all videos sequentially."""
        log_stream = LogCapture(self.log_message)
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = log_stream
        sys.stderr = log_stream

        total = len(self.video_files)
        success_count = 0

        try:
            for idx, video_path in enumerate(self.video_files):
                if self._cancelled:
                    self.log_message.emit("⚠️ Batch đã bị hủy bởi người dùng.")
                    break

                video_name = os.path.basename(video_path)
                self.batch_progress.emit(idx + 1, total, video_name)
                self.log_message.emit(
                    f"\n{'='*60}\n"
                    f"📹 [{idx + 1}/{total}] Đang xử lý: {video_name}\n"
                    f"{'='*60}"
                )

                # Build per-video config
                base_name = os.path.splitext(video_name)[0]
                output_video = os.path.join(
                    self.output_folder, f"{base_name}_dubbed.mp4"
                )

                config = dict(self.base_config)
                config["input_video"] = video_path
                config["output_video"] = output_video

                try:
                    results = self._run_single_pipeline(config)
                    if self._cancelled:
                        # Video này dừng dở dang do hủy — không tính thành công
                        self.log_message.emit("⚠️ Batch đã bị hủy bởi người dùng.")
                        break
                    success_count += 1
                    self.video_finished.emit(video_path, results)
                    self.log_message.emit(
                        f"✅ [{idx + 1}/{total}] Hoàn tất: {video_name}"
                    )
                except ManualTranslationRequired as e:
                    # Không phải lỗi: video này chờ bản dịch tay. Prompt đã nằm
                    # trong work_dir, transcript đã cache — chạy lại kèm file
                    # bản dịch là tiếp tục được. Batch đi tiếp video sau.
                    self.video_error.emit(video_path, str(e))
                    self.log_message.emit(
                        f"⏸️ [{idx + 1}/{total}] Chờ dịch tay: {video_name}\n"
                        f"   Prompt: {e.prompt_path}"
                    )
                except Exception as e:
                    error_msg = f"{type(e).__name__}: {str(e)}"
                    self.video_error.emit(video_path, error_msg)
                    self.log_message.emit(
                        f"❌ [{idx + 1}/{total}] Lỗi: {video_name}\n   {error_msg}"
                    )
                    # Continue to next video, don't stop the whole batch

        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

        self.log_message.emit(
            f"\n🏁 Batch hoàn tất: {success_count}/{total} video thành công"
        )
        self.batch_finished.emit(success_count, total)

    def _run_single_pipeline(self, cfg: Dict[str, Any]) -> Dict[str, str]:
        """
        Run the 4-step pipeline for a single video.

        Supports RESUME: if intermediate files exist from a previous failed run,
        completed steps are skipped automatically.
        """
        import json
        import shutil
        from video_long_tieng.transcriber import VideoLongTieng
        from video_long_tieng.translator import Translator, TranslationQuotaExhausted
        from video_long_tieng.pipeline import export_manual_prompt
        from video_long_tieng.tts import VoiceGenerator
        from video_long_tieng.mixer import VideoMixer
        from video_long_tieng.subtitle import SubtitleExporter
        from video_long_tieng.utils import ensure_dir, validate_file, get_audio_duration, format_duration

        input_video = cfg["input_video"]
        output_video = cfg["output_video"]
        validate_file(input_video)

        base_name = os.path.splitext(os.path.basename(input_video))[0]
        output_dir = os.path.dirname(output_video) or "output"
        work_dir = os.path.join(output_dir, f".{base_name}_work")
        ensure_dir(work_dir)
        ensure_dir(output_dir)

        results = {}
        pipeline_success = False

        # Paths for intermediate cached files
        transcript_path = os.path.join(work_dir, "transcript.json")
        translated_path = os.path.join(work_dir, "translated.json")
        segments_audio_dir = os.path.join(work_dir, "segments_audio")

        try:
            # STEP 1: Transcribe
            if self._cancelled:
                return results
            self.step_started.emit(0)

            if os.path.exists(transcript_path):
                self.log_message.emit("📝 Bước 1/4: Nhận dạng — ĐÃ CÓ CACHE ⏩")
                with open(transcript_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                segments = cached["segments"]
                detected_lang = cached.get("language", "unknown")
            else:
                duration = get_audio_duration(input_video)
                if duration:
                    self.log_message.emit(f"⏱️ Thời lượng: {format_duration(duration)}")

                if cfg.get("transcribe_source") == "ocr":
                    from video_long_tieng.ocr_subs import HardSubOCR
                    self.log_message.emit("📝 Bước 1/4: Đọc phụ đề cứng (OCR)")
                    transcriber = HardSubOCR(
                        lang=cfg.get("ocr_lang", "ch"),
                        sample_fps=cfg.get("ocr_sample_fps", 3.0),
                        crop_top=cfg.get("ocr_crop_top", 0.72),
                        crop_bottom=cfg.get("ocr_crop_bottom", 1.0),
                        device=cfg.get("device"),
                    )
                else:
                    self.log_message.emit("📝 Bước 1/4: Nhận dạng giọng nói")
                    transcriber = VideoLongTieng(
                        model=cfg.get("whisper_model", "base"),
                        device=cfg.get("device"),
                    )
                transcription = transcriber.transcribe(input_video, language=cfg.get("language"))
                segments = transcription["segments"]
                detected_lang = transcription.get("language", "unknown")
                self.log_message.emit(f"✅ Nhận dạng xong! {len(segments)} segments")

                with open(transcript_path, "w", encoding="utf-8") as f:
                    json.dump({
                        "language": detected_lang,
                        "text": transcription.get("text", ""),
                        "segments": [
                            {"start": s["start"], "end": s["end"], "text": s["text"]}
                            for s in segments
                        ]
                    }, f, ensure_ascii=False, indent=2)

            self.step_finished.emit(0)

            # STEP 2: Translate
            if self._cancelled:
                return results
            self.step_started.emit(1)

            # File bản dịch do người dùng đưa vào LUÔN thắng cache: họ vừa dán nó
            # vào để thay thế bản dịch cũ, đọc lại translated.json sẽ phớt lờ nó.
            if not cfg.get("translation_file") and os.path.exists(translated_path):
                self.log_message.emit("🌐 Bước 2/4: Dịch thuật — ĐÃ CÓ CACHE ⏩")
                with open(translated_path, "r", encoding="utf-8") as f:
                    translated_segments = json.load(f)
            else:
                self.log_message.emit("🌐 Bước 2/4: Dịch thuật")

                engine = cfg.get("translate_engine", "gemini")

                def _make_translator(eng: str) -> Translator:
                    return Translator(
                        source_lang="auto",
                        target_lang="vi",
                        engine=eng,
                        style=cfg.get("translate_style", "review"),
                        api_key=cfg.get("gemini_api_key"),
                        api_keys=cfg.get("gemini_api_keys"),
                        fallback_to_google=False,
                    )

                unavailable = None
                try:
                    translator = _make_translator(engine)
                except TranslationQuotaExhausted as exc:
                    unavailable = str(exc)
                    translator = _make_translator("manual")

                translator.set_source_lang(detected_lang)
                translation_file = cfg.get("translation_file")

                if translation_file:
                    manual_lines = translator.load_manual_translation_file(
                        translation_file, segments
                    )
                    translated_segments = translator.apply_manual_translation(segments, manual_lines)
                elif engine == "manual" or unavailable:
                    if unavailable:
                        self.log_message.emit(f"⚠️ {unavailable}")
                    raise export_manual_prompt(
                        translator, segments, work_dir, self.log_message.emit
                    )
                else:
                    try:
                        translated_segments = translator.translate_segments(
                            segments, should_cancel=lambda: self._cancelled
                        )
                    except TranslationQuotaExhausted as exc:
                        self.log_message.emit(f"\n⚠️ {exc}")
                        raise export_manual_prompt(
                            translator, segments, work_dir, self.log_message.emit
                        ) from exc

                # Hủy giữa chừng: không lưu bản dịch dở dang vào cache resume
                if self._cancelled:
                    return results

                self.log_message.emit(f"✅ Dịch xong! {len(translated_segments)} segments")

                with open(translated_path, "w", encoding="utf-8") as f:
                    json.dump(translated_segments, f, ensure_ascii=False, indent=2)

            # Strip any "[N]" numbering artifacts before TTS/subtitles
            translated_segments = [
                {**seg, "text": Translator.clean_translation_text(seg.get("text", ""))}
                for seg in translated_segments
            ]

            self.step_finished.emit(1)

            # STEP 3: Generate Voice
            if self._cancelled:
                return results
            self.step_started.emit(2)

            has_cached_audio = (
                os.path.isdir(segments_audio_dir)
                and len(os.listdir(segments_audio_dir)) >= len(translated_segments)
            )

            if has_cached_audio:
                self.log_message.emit("🔊 Bước 3/4: Tạo giọng đọc — ĐÃ CÓ CACHE ⏩")
                voiced_segments = []
                for i, seg in enumerate(translated_segments):
                    audio_path = os.path.join(segments_audio_dir, f"segment_{i:04d}.wav")
                    voiced_segments.append({
                        "start": seg["start"],
                        "end": seg["end"],
                        "text": seg["text"],
                        "audio_path": audio_path if os.path.exists(audio_path) else None,
                    })
            else:
                self.log_message.emit("🔊 Bước 3/4: Tạo giọng đọc")

                voice_gen = VoiceGenerator(
                    voice=cfg.get("voice"),
                    ref_audio=cfg.get("ref_audio"),
                    speed=cfg.get("speed", 1.0),
                    auto_fit=cfg.get("auto_fit", True),
                    max_fit_speed=cfg.get("max_fit_speed", 1.25),
                    temperature=cfg.get("temperature", 0.8),
                    emotion=cfg.get("emotion", "natural"),
                    tts_engine=cfg.get("tts_engine", "vieneu"),
                    ausync_api_key=cfg.get("ausync_api_key"),
                    ausync_voice_id=cfg.get("ausync_voice_id"),
                    ausync_model=cfg.get("ausync_model", "fast"),
                )

                voiced_segments = voice_gen.generate_segments_audio(
                    translated_segments, segments_audio_dir,
                    should_cancel=lambda: self._cancelled,
                )
                if self._cancelled:
                    return results
                self.log_message.emit(f"✅ Tạo giọng xong! {len(voiced_segments)} segments")

            self.step_finished.emit(2)

            # STEP 4: Mix Video
            if self._cancelled:
                return results
            self.step_started.emit(3)
            self.log_message.emit("🎞️ Bước 4/4: Ghép video")

            mixer = VideoMixer()
            burn_subs = cfg.get("burn_subs", True)
            mixer.create_dubbed_video(
                input_video, voiced_segments, output_video,
                burn_subs=burn_subs,
                subtitle_segments=translated_segments,
                keep_background=cfg.get("keep_background", True),
                duck_db=cfg.get("duck_db", 10.0),
                bg_gain_db=cfg.get("bg_gain_db", 0.0),
                voice_gain_db=cfg.get("voice_gain_db", 0.0),
                visual=cfg.get("visual"),
            )
            results["video"] = output_video

            # Export SRT
            if cfg.get("export_srt", True):
                if burn_subs:
                    srt_dir = os.path.join(output_dir, "subtitles")
                    ensure_dir(srt_dir)
                    srt_path = os.path.join(
                        srt_dir,
                        os.path.splitext(os.path.basename(output_video))[0] + ".srt"
                    )
                else:
                    srt_path = os.path.splitext(output_video)[0] + ".srt"

                exporter = SubtitleExporter()
                # SRT dùng timestamp giọng thực tế phát (đã retime) để khớp tiếng
                srt_segments = mixer.last_sync_segments or translated_segments
                exporter.to_srt(srt_segments, srt_path)
                results["srt"] = srt_path

            self.step_finished.emit(3)
            pipeline_success = True

        finally:
            # Only clean up on success; keep files for resume on error
            if pipeline_success and not cfg.get("keep_temp", False) and os.path.exists(work_dir):
                shutil.rmtree(work_dir)

        return results
