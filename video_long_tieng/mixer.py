"""
Video Mixer module - Combines generated Vietnamese audio with original video.
Uses FFmpeg to replace audio track, optionally burn subtitles, and produce final dubbed video.
"""

import os
import subprocess
import tempfile
from typing import Optional, List, Dict, Any

from pydub import AudioSegment

from video_long_tieng.utils import ensure_dir, get_audio_duration
from video_long_tieng.subtitle import SubtitleExporter
from video_long_tieng.visual import VisualConfig, LogoVisual, BlurRegion


class VideoMixer:
    """
    Mix generated Vietnamese voice audio with original video.
    Supports replacing audio and burning styled subtitles into video.
    """

    def __init__(self):
        """Initialize VideoMixer."""
        self._exporter = SubtitleExporter()
        # Sau mỗi lần ghép audio: các segment với start/end ĐÃ RETIME theo vị
        # trí giọng thực tế phát (kể cả phần bị đẩy lùi). Dùng cho phụ đề để
        # chữ luôn khớp với tiếng.
        self.last_sync_segments: Optional[List[Dict[str, Any]]] = None

    @staticmethod
    def _get_video_duration_ms(video_path: str) -> int:
        """
        Get video duration in milliseconds using ffprobe.

        Args:
            video_path: Path to video file

        Returns:
            Duration in milliseconds
        """
        duration = get_audio_duration(video_path)
        if duration is None:
            raise RuntimeError(f"Không thể lấy thông tin thời lượng video: {video_path}")
        return int(duration * 1000)

    @staticmethod
    def _get_video_resolution(video_path: str) -> tuple:
        """
        Get video resolution (width, height) using ffprobe.

        Args:
            video_path: Path to video file

        Returns:
            Tuple of (width, height). Defaults to (1920, 1080) on failure.
        """
        try:
            cmd = [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=p=0:s=x",
                video_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if result.returncode == 0 and "x" in result.stdout.strip():
                parts = result.stdout.strip().split("x")
                return int(parts[0]), int(parts[1])
        except Exception:
            pass
        return 1920, 1080

    # RMS level (dBFS) the dubbed voice is normalized to. ~-16 dBFS is a
    # typical dialogue level — comparable to the original soundtrack, so the
    # Vietnamese voice doesn't sound quieter than the video it replaces.
    TARGET_VOICE_DBFS = -16.0

    @classmethod
    def _normalize_voice_segment(
        cls,
        audio: AudioSegment,
        target_dbfs: Optional[float] = None,
        peak_ceiling_db: float = -1.0,
    ) -> AudioSegment:
        """
        Bring one TTS clip to the target RMS level without clipping.

        TTS engines often render noticeably quieter than the original
        soundtrack; per-segment normalization also evens out level
        differences between segments. The boost is capped so the clip's
        peak never exceeds ``peak_ceiling_db``.
        """
        if target_dbfs is None:
            target_dbfs = cls.TARGET_VOICE_DBFS
        if audio.dBFS == float("-inf"):
            return audio  # pure silence, nothing to normalize
        gain = target_dbfs - audio.dBFS
        gain = min(gain, peak_ceiling_db - audio.max_dBFS)  # clip protection
        if abs(gain) < 0.1:
            return audio
        return audio.apply_gain(gain)

    @classmethod
    def _compute_voice_track(
        cls,
        segments: List[Dict[str, Any]],
        total_duration_ms: int,
        gap_silence_ms: int = 120,
        voice_gain_db: float = 0.0,
        normalize_voice: bool = True,
    ) -> tuple:
        """
        Place each segment's audio onto a video-length silent track without overlap.

        Each segment is placed at its original timestamp when there is room, but
        if a previous (often longer) Vietnamese segment would still be playing,
        the next one is pushed back so two voices never overlap. This trades a
        little lip-sync drift for clean, non-overlapping speech — important for
        dubbing, where overlapping voices are unintelligible.

        Shared by ``merge_segments_audio`` (voice-only output) and
        ``mix_voice_with_background`` (voice ducked over the original audio), so
        both use identical placement logic.

        Args:
            segments: List of segments with 'start', 'end', 'audio_path'
            total_duration_ms: Total duration of the video in milliseconds
            gap_silence_ms: Minimum silence gap inserted between two segments
                            when the later one has to be pushed back
            voice_gain_db: Extra gain applied to every voice clip on top of
                           normalization (positive = louder voice)
            normalize_voice: Normalize each clip to TARGET_VOICE_DBFS so the
                             dubbed voice matches typical dialogue loudness

        Returns:
            Tuple of:
              - voice_track: AudioSegment of length ``total_duration_ms``
              - placements: list of (placement_ms, length_ms) for each placed segment
              - sync_segments: the placed segments with 'start'/'end' rewritten
                to the ACTUAL playback time of their audio — subtitles built
                from these stay in sync with the dubbed voice
              - stats: dict with 'pushed_count', 'max_drift_ms', 'overflow_ms'
        """
        playable = sorted(
            (s for s in segments if s.get("audio_path") and os.path.exists(s["audio_path"])),
            key=lambda s: s["start"],
        )

        # Pass 1: compute non-overlapping placements.
        # cursor_ms tracks where the previous segment (plus gap) finished.
        placed = []  # list of (placement_ms, audio, segment)
        cursor_ms = 0
        pushed_count = 0
        max_drift_ms = 0

        for segment in playable:
            audio = AudioSegment.from_wav(segment["audio_path"])
            if normalize_voice:
                audio = cls._normalize_voice_segment(audio)
            if abs(voice_gain_db) > 0.01:
                audio = audio.apply_gain(voice_gain_db)
            desired_ms = int(segment["start"] * 1000)
            placement_ms = max(desired_ms, cursor_ms)

            drift = placement_ms - desired_ms
            if drift > 0:
                pushed_count += 1
                max_drift_ms = max(max_drift_ms, drift)

            placed.append((placement_ms, audio, segment))
            cursor_ms = placement_ms + len(audio) + gap_silence_ms

        # Pass 2: build the track. Length stays equal to the video duration, so
        # any audio pushed past the end is truncated rather than lengthening the
        # video (overlay keeps the base track's length).
        voice_track = AudioSegment.silent(duration=total_duration_ms)
        placements = []
        sync_segments = []
        for placement_ms, audio, segment in placed:
            voice_track = voice_track.overlay(audio, position=placement_ms)
            placements.append((placement_ms, len(audio)))
            sync_segments.append({
                **segment,
                "start": placement_ms / 1000.0,
                "end": (placement_ms + len(audio)) / 1000.0,
            })

        stats = {
            "pushed_count": pushed_count,
            "max_drift_ms": max_drift_ms,
            # cursor_ms holds the end of the last placed segment (+gap)
            "overflow_ms": max(0, cursor_ms - gap_silence_ms - total_duration_ms),
        }
        return voice_track, placements, sync_segments, stats

    @staticmethod
    def _report_placement_stats(stats: Dict[str, Any]) -> None:
        """Warn the user about pushed-back segments / tail overflow."""
        if stats["pushed_count"]:
            print(
                f"⚠️ {stats['pushed_count']} đoạn bị đẩy lùi để tránh chồng tiếng "
                f"(lệch tối đa {stats['max_drift_ms'] / 1000:.1f}s)."
            )
        if stats["overflow_ms"] > 0:
            print(
                f"⚠️ Audio dài hơn video {stats['overflow_ms'] / 1000:.1f}s, phần đuôi bị cắt. "
                f"Cân nhắc rút gọn bản dịch hoặc tăng --speed."
            )

    def merge_segments_audio(
        self,
        segments: List[Dict[str, Any]],
        total_duration_ms: int,
        output_path: str,
        gap_silence_ms: int = 120,
        voice_gain_db: float = 0.0,
    ) -> str:
        """
        Merge individual segment audio files into a single continuous audio track.

        Produces a voice-only track (original background dropped). Use
        ``mix_voice_with_background`` to keep the original music/ambience.

        Args:
            segments: List of segments with 'start', 'end', 'audio_path'
            total_duration_ms: Total duration of the video in milliseconds
            output_path: Path to save the merged audio file
            gap_silence_ms: Minimum silence gap inserted between two segments
                            when the later one has to be pushed back

        Returns:
            Path to the merged audio file
        """
        ensure_dir(os.path.dirname(output_path))

        voice_track, _, sync_segments, stats = self._compute_voice_track(
            segments, total_duration_ms, gap_silence_ms,
            voice_gain_db=voice_gain_db,
        )
        self.last_sync_segments = sync_segments
        voice_track.export(output_path, format="wav")
        self._report_placement_stats(stats)

        print(f"🎵 Đã ghép audio: {output_path}")
        return output_path

    @staticmethod
    def _has_audio_stream(video_path: str) -> bool:
        """Return True if the video has at least one audio stream."""
        try:
            cmd = [
                "ffprobe", "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=index",
                "-of", "csv=p=0",
                video_path,
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return result.returncode == 0 and result.stdout.strip() != ""
        except Exception:
            return False

    @staticmethod
    def _extract_original_audio(video_path: str, output_wav: str) -> str:
        """Extract the original audio track to a WAV file via FFmpeg."""
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-vn",
            "-ac", "2",
            "-ar", "44100",
            output_wav,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg lỗi khi tách audio gốc: {result.stderr}")
        return output_wav

    @staticmethod
    def _duck_regions(
        background: AudioSegment,
        regions_ms: List[tuple],
        duck_db: float,
    ) -> AudioSegment:
        """
        Lower the background volume by ``duck_db`` over the given time regions.

        Overlapping regions are merged first so each span is attenuated once.
        Regions are clamped to the background length.

        Args:
            background: The background AudioSegment
            regions_ms: List of (start_ms, end_ms) spans to duck
            duck_db: Positive number of dB to reduce the background by in those spans

        Returns:
            A new AudioSegment with the regions attenuated
        """
        if not regions_ms or duck_db <= 0:
            return background

        length = len(background)
        spans = sorted((max(0, s), min(length, e)) for s, e in regions_ms if e > s)
        if not spans:
            return background

        # Merge overlapping / adjacent spans
        merged = [list(spans[0])]
        for start, end in spans[1:]:
            if start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])

        out = AudioSegment.empty()
        cursor = 0
        for start, end in merged:
            if start < cursor:
                start = cursor
            if start >= end:
                continue
            out += background[cursor:start]
            out += background[start:end] - duck_db  # attenuate this span
            cursor = end
        out += background[cursor:]
        return out

    def mix_voice_with_background(
        self,
        video_path: str,
        segments: List[Dict[str, Any]],
        total_duration_ms: int,
        output_path: str,
        gap_silence_ms: int = 120,
        duck_db: float = 10.0,
        bg_gain_db: float = 0.0,
        duck_pad_ms: int = 150,
        voice_gain_db: float = 0.0,
    ) -> str:
        """
        Mix the Vietnamese voice over the original audio, ducking it under speech.

        Instead of throwing away the original soundtrack, this keeps music and
        ambience and lowers them by ``duck_db`` only while a dubbed line plays,
        then overlays the Vietnamese voice on top — the approach used by most
        professional dubs.

        Args:
            video_path: Path to original video (source of background audio)
            segments: Segments with 'start', 'end', 'audio_path'
            total_duration_ms: Total duration of the video in milliseconds
            gap_silence_ms: Minimum silence gap between pushed-back segments
            duck_db: dB to lower the background by while a line plays (e.g. 10)
            bg_gain_db: Constant gain applied to the whole background (negative
                        lowers the music globally; 0 keeps it as-is)
            duck_pad_ms: Extra ms before/after each line included in the duck,
                         so the music dips slightly ahead and recovers smoothly
            voice_gain_db: Extra gain on the dubbed voice on top of the
                           automatic normalization (positive = louder voice)

        Returns:
            Path to the mixed audio file
        """
        ensure_dir(os.path.dirname(output_path))

        voice_track, placements, sync_segments, stats = self._compute_voice_track(
            segments, total_duration_ms, gap_silence_ms,
            voice_gain_db=voice_gain_db,
        )
        self.last_sync_segments = sync_segments

        # Extract and normalise the original audio to the video length.
        tmp_bg = output_path.rsplit(".", 1)[0] + "_bg.wav"
        try:
            self._extract_original_audio(video_path, tmp_bg)
            background = AudioSegment.from_file(tmp_bg)
        finally:
            if os.path.exists(tmp_bg):
                os.remove(tmp_bg)

        if len(background) < total_duration_ms:
            background += AudioSegment.silent(
                duration=total_duration_ms - len(background)
            )
        else:
            background = background[:total_duration_ms]

        if abs(bg_gain_db) > 0.01:
            background = background + bg_gain_db  # global music level

        # Duck the background under each placed line (padded for a smooth dip).
        regions = [
            (placement_ms - duck_pad_ms, placement_ms + length_ms + duck_pad_ms)
            for placement_ms, length_ms in placements
        ]
        background = self._duck_regions(background, regions, duck_db)

        # Match params before overlaying so the two tracks mix cleanly.
        voice_track = (
            voice_track.set_frame_rate(background.frame_rate)
            .set_channels(background.channels)
        )
        final = background.overlay(voice_track)
        final.export(output_path, format="wav")

        self._report_placement_stats(stats)
        print(f"🎵 Đã ghép audio (giữ nhạc nền, duck {duck_db:.0f}dB): {output_path}")
        return output_path

    def replace_audio_in_video(
        self,
        video_path: str,
        audio_path: str,
        output_path: str,
    ) -> str:
        """
        Replace the audio track in a video with new audio (no subtitle burning).

        Args:
            video_path: Path to original video
            audio_path: Path to new audio track (WAV)
            output_path: Path to save the output video

        Returns:
            Path to the output video
        """
        ensure_dir(os.path.dirname(output_path))

        cmd = [
            "ffmpeg",
            "-y",                      # Overwrite output
            "-i", video_path,          # Input video
            "-i", audio_path,          # Input new audio
            "-c:v", "copy",            # Copy video stream (no re-encoding)
            "-map", "0:v:0",           # Use video from first input
            "-map", "1:a:0",           # Use audio from second input
            "-shortest",              # Match shortest stream duration
            output_path
        ]

        print(f"🎞️ Đang ghép video + audio...")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)

        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg lỗi: {result.stderr}")

        print(f"✅ Video đã lưu: {output_path}")
        return output_path

    @staticmethod
    def _escape_ffmpeg_path(filepath: str) -> str:
        """
        Escape file path for use in FFmpeg filter expressions on Windows.

        FFmpeg filters require special escaping:
        - Backslashes → forward slashes
        - Colons → escaped with backslash (C: → C\\:)
        - Single quotes inside path → escaped
        - Spaces and special chars → handled by single-quoting the whole path

        Args:
            filepath: Raw file path

        Returns:
            Escaped path safe for FFmpeg filter expressions
        """
        escaped = filepath.replace("\\", "/")
        escaped = escaped.replace(":", "\\:")
        # Escape single quotes if any in path
        escaped = escaped.replace("'", "'\\''")
        return escaped

    @staticmethod
    def _parse_ffmpeg_error(stderr: Optional[str]) -> str:
        """Extract the meaningful tail of an FFmpeg stderr dump (skip banner lines)."""
        stderr_lines = stderr.strip().split("\n") if stderr else []
        error_lines = [
            line for line in stderr_lines
            if not line.startswith("ffmpeg version")
            and not line.startswith("  built with")
            and not line.startswith("  configuration:")
            and not line.startswith("  lib")
            and not line.startswith("  Copyright")
            and line.strip()
        ]
        return "\n".join(error_lines[-5:]) if error_lines else (stderr or "")[:300]

    @staticmethod
    def _build_blur_chain(regions, width: int, height: int, in_label: str = "[0:v]") -> tuple:
        """
        Build filter_complex fragments làm mờ từng vùng chữ nhật (che sub gốc).

        Với mỗi vùng: tách luồng, crop đúng vùng, boxblur rồi overlay lại đúng
        chỗ — nên chỉ vùng đó bị mờ. Áp dụng TRƯỚC logo/phụ đề để phụ đề mới đè
        lên vẫn sắc nét.

        Returns:
            Tuple (filter_parts, out_label). Nếu không có vùng hợp lệ, trả về
            ([], in_label) để chuỗi filter phía sau nối tiếp bình thường.
        """
        parts = []
        cur = in_label
        idx = 0
        for r in (regions or []):
            x = max(0, int(round(width * r.x_frac)))
            y = max(0, int(round(height * r.y_frac)))
            w = int(round(width * r.w_frac))
            h = int(round(height * r.h_frac))
            # Kẹp vùng nằm gọn trong khung hình
            w = min(w, width - x)
            h = min(h, height - y)
            if w < 2 or h < 2:
                continue
            # Bán kính blur tỉ lệ theo cạnh ngắn → luôn xoá được chữ, mọi độ phân giải.
            radius = max(2, int(round(min(w, h) * 0.12 * max(0.3, r.strength))))
            radius = min(radius, (min(w, h) // 2) - 1) if min(w, h) > 6 else 2
            base = f"[bb{idx}base]"
            cpy = f"[bb{idx}cpy]"
            blr = f"[bb{idx}blur]"
            out = f"[bb{idx}out]"
            parts.append(f"{cur}split{base}{cpy}")
            parts.append(f"{cpy}crop={w}:{h}:{x}:{y},boxblur={radius}:2{blr}")
            parts.append(f"{base}{blr}overlay={x}:{y}{out}")
            cur = out
            idx += 1
        return parts, cur

    @staticmethod
    def _build_logo_chain(logo: LogoVisual, width: int, height: int,
                          in_label: str = "[0:v]") -> tuple:
        """
        Build the filter_complex fragments that scale + overlay the logo.

        The logo is FFmpeg input index 2 (0=video, 1=audio). A still image
        input holds its last frame for the whole video (overlay default
        eof_action=repeat), so no -loop is needed. ``in_label`` is the base
        video stream to overlay onto (so blur can run before the logo).

        Returns:
            Tuple (filter_parts, out_label): filter strings ending with the
            video stream labelled ``out_label`` that has the logo applied.
        """
        logo_w = max(16, int(round(width * logo.width_frac)))
        x = int(round(width * logo.x_frac))
        y = int(round(height * logo.y_frac))

        chain = f"[2:v]scale={logo_w}:-1,format=rgba"
        if logo.opacity < 0.999:
            chain += f",colorchannelmixer=aa={max(0.0, min(1.0, logo.opacity)):.3f}"
        parts = [
            chain + "[logo]",
            f"{in_label}[logo]overlay={x}:{y}[withlogo]",
        ]
        return parts, "[withlogo]"

    def render_video(
        self,
        video_path: str,
        audio_path: str,
        output_path: str,
        ass_path: Optional[str] = None,
        logo: Optional[LogoVisual] = None,
        blur_regions=None,
    ) -> str:
        """
        Render the final video: replace audio, optionally blur regions (che sub
        gốc), burn ASS subtitles and overlay a logo/watermark.

        With no subtitles, logo or blur region the video stream is stream-copied
        (fast). Otherwise the video is re-encoded with a filter_complex chain:
        blur regions first, logo overlay, subtitles on top.

        Subtitle burning tries FFmpeg's 'ass' filter first, falls back to the
        'subtitles' filter, then to logo-only, then to a plain audio swap —
        the pipeline never crashes just because burning failed.

        Args:
            video_path: Path to original video
            audio_path: Path to new audio track (WAV)
            output_path: Path to save the output video
            ass_path: Path to ASS subtitle file to burn (None = no subtitles)
            logo: LogoVisual overlay config (None = no logo)

        Returns:
            Path to the output video
        """
        ensure_dir(os.path.dirname(output_path))

        blur_regions = blur_regions or []

        if not ass_path and not logo and not blur_regions:
            return self.replace_audio_in_video(video_path, audio_path, output_path)

        width, height = self._get_video_resolution(video_path)

        def build_cmd(sub_filter: Optional[str], with_logo: bool) -> List[str]:
            parts = []
            video_label = "[0:v]"
            # Làm mờ vùng sub gốc TRƯỚC, để logo/phụ đề mới đè lên vẫn sắc nét.
            if blur_regions:
                blur_parts, video_label = self._build_blur_chain(
                    blur_regions, width, height, video_label
                )
                parts.extend(blur_parts)
            if with_logo and logo:
                logo_parts, video_label = self._build_logo_chain(
                    logo, width, height, video_label
                )
                parts.extend(logo_parts)

            if sub_filter and ass_path:
                ass_escaped = self._escape_ffmpeg_path(ass_path)
                parts.append(f"{video_label}{sub_filter}='{ass_escaped}'[vout]")
            else:
                parts.append(f"{video_label}null[vout]")

            cmd = ["ffmpeg", "-y", "-i", video_path, "-i", audio_path]
            if with_logo and logo:
                cmd += ["-i", logo.path]
            cmd += [
                "-filter_complex", ";".join(parts),
                "-map", "[vout]",
                "-map", "1:a:0",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", "18",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                output_path,
            ]
            return cmd

        # Build the attempt list from strongest to weakest
        blur_lbl = " + làm mờ" if blur_regions else ""
        attempts = []
        if ass_path:
            attempts.append(("phụ đề (ass)" + (" + logo" if logo else "") + blur_lbl, build_cmd("ass", bool(logo))))
            attempts.append(("phụ đề (subtitles)" + (" + logo" if logo else "") + blur_lbl, build_cmd("subtitles", bool(logo))))
        if logo:
            attempts.append(("logo (không phụ đề)" + blur_lbl, build_cmd(None, True)))
        # Blur-only (no subs, no logo) — vẫn cần một lượt render để giữ blur.
        if blur_regions and not ass_path and not logo:
            attempts.append(("làm mờ vùng sub gốc", build_cmd(None, False)))

        desc = " + ".join(
            p for p in ["audio", "phụ đề" if ass_path else "",
                        "logo" if logo else "", "làm mờ" if blur_regions else ""] if p
        )
        print(f"🎞️ Đang render video ({desc})...")

        for label, cmd in attempts:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
            if result.returncode == 0:
                print(f"✅ Video đã lưu ({label}): {output_path}")
                return output_path
            print(f"⚠️ Render {label} thất bại: {self._parse_ffmpeg_error(result.stderr)}")

        # Last resort: plain audio replacement so the pipeline still finishes
        print("⚠️ Không thể burn phụ đề/logo. Tạo video chỉ thay audio...")
        print("💡 Phụ đề SRT vẫn được xuất riêng để dùng trong video player.")
        return self.replace_audio_in_video(video_path, audio_path, output_path)

    def replace_audio_and_burn_subs(
        self,
        video_path: str,
        audio_path: str,
        ass_path: str,
        output_path: str,
    ) -> str:
        """
        Replace audio AND burn ASS subtitles into video.

        Backward-compatible wrapper around ``render_video`` (no logo).
        """
        return self.render_video(video_path, audio_path, output_path, ass_path=ass_path)

    def create_dubbed_video(
        self,
        video_path: str,
        segments: List[Dict[str, Any]],
        output_path: str,
        burn_subs: bool = True,
        subtitle_segments: Optional[List[Dict[str, Any]]] = None,
        keep_background: bool = True,
        duck_db: float = 10.0,
        bg_gain_db: float = 0.0,
        voice_gain_db: float = 0.0,
        visual=None,
    ) -> str:
        """
        Full pipeline: merge segment audios, optionally burn subtitles, and produce video.

        Args:
            video_path: Path to original video
            segments: Segments with 'start', 'end', 'audio_path', 'text'
            output_path: Path to save final dubbed video
            burn_subs: If True, burn subtitles into the video
            subtitle_segments: Segments to use for subtitles.
                             If None, uses the same segments (which have 'text').
            keep_background: If True (and the video has audio), keep the original
                             music/ambience and duck it under the dubbed voice
                             instead of replacing the soundtrack entirely.
            duck_db: dB to lower the background by while a line plays.
            bg_gain_db: Constant gain on the whole background (negative = quieter).
            voice_gain_db: Extra gain on the dubbed voice on top of the
                           automatic normalization (positive = louder voice).
            visual: VisualConfig (hoặc dict tương đương) — vị trí phụ đề và
                    logo overlay. None = phụ đề mặc định giữa-dưới, không logo.

        Returns:
            Path to the final video
        """
        visual = VisualConfig.normalize(visual)
        logo = visual.logo if visual else None
        blur_regions = visual.blur_regions if visual else []
        # Xóa kết quả retime của lần chạy trước (nếu mixer được tái sử dụng)
        self.last_sync_segments = None
        # Get video duration
        video_duration_ms = self._get_video_duration_ms(video_path)

        # Build the new audio track. Keep the original soundtrack (ducked under
        # the voice) when possible, otherwise fall back to a voice-only track.
        temp_audio = output_path.rsplit(".", 1)[0] + "_audio.wav"
        if keep_background and self._has_audio_stream(video_path):
            self.mix_voice_with_background(
                video_path, segments, video_duration_ms, temp_audio,
                duck_db=duck_db, bg_gain_db=bg_gain_db,
                voice_gain_db=voice_gain_db,
            )
        else:
            if keep_background:
                print("ℹ️ Video không có audio gốc — dùng track giọng đọc đơn thuần.")
            self.merge_segments_audio(
                segments, video_duration_ms, temp_audio,
                voice_gain_db=voice_gain_db,
            )

        try:
            if burn_subs:
                # Generate ASS subtitle file. Ưu tiên segments đã retime theo vị
                # trí giọng thực tế phát để chữ khớp với tiếng (giọng có thể bị
                # đẩy lùi so với timestamp Whisper gốc).
                if self.last_sync_segments:
                    sub_segments = self.last_sync_segments
                else:
                    sub_segments = subtitle_segments if subtitle_segments is not None else segments
                temp_ass = output_path.rsplit(".", 1)[0] + "_subs.ass"

                # Get video resolution for proper subtitle scaling
                width, height = self._get_video_resolution(video_path)

                # No custom visual → default placement (bottom center) with
                # the modern white-on-outline style
                sub = (visual or VisualConfig()).subtitle
                self._exporter.to_ass(
                    sub_segments,
                    temp_ass,
                    video_width=width,
                    video_height=height,
                    font_size=sub.font_size(height),
                    alignment=sub.ass_alignment(),
                    margin_v=sub.margin_v(height),
                    **sub.ass_style_params(height),
                )

                # Replace audio, blur old-sub regions, burn subtitles, overlay logo
                result = self.render_video(
                    video_path, temp_audio, output_path,
                    ass_path=temp_ass, logo=logo, blur_regions=blur_regions,
                )

                # Clean up temp ASS
                if os.path.exists(temp_ass):
                    os.remove(temp_ass)
            else:
                # No subtitle burning — still blur old-sub regions + overlay logo
                result = self.render_video(
                    video_path, temp_audio, output_path,
                    logo=logo, blur_regions=blur_regions,
                )
        finally:
            # Clean up temp audio
            if os.path.exists(temp_audio):
                os.remove(temp_audio)

        return result

