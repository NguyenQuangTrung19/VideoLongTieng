"""
Utility functions for VideoLongTieng.
"""

import os
import re
import subprocess
import json
from typing import Optional, List, Dict, Any, Tuple


# Supported audio/video file extensions
SUPPORTED_EXTENSIONS = {
    ".mp4", ".mp3", ".wav", ".m4a", ".flac", ".ogg",
    ".webm", ".avi", ".mkv", ".wma", ".aac", ".mov"
}


def validate_file(filepath: str) -> None:
    """
    Validate that a file exists and is a supported format.

    Args:
        filepath: Path to the file to validate

    Raises:
        FileNotFoundError: If the file doesn't exist
        ValueError: If the file format is not supported
    """
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"File không tồn tại: {filepath}")

    ext = os.path.splitext(filepath)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Định dạng '{ext}' không được hỗ trợ. "
            f"Các định dạng hỗ trợ: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )


def ensure_dir(directory: str) -> None:
    """
    Create directory if it doesn't exist.

    Args:
        directory: Path to directory to create
    """
    if directory:
        os.makedirs(directory, exist_ok=True)


def get_audio_duration(filepath: str) -> Optional[float]:
    """
    Get the duration of an audio/video file in seconds using ffprobe.

    Args:
        filepath: Path to the audio/video file

    Returns:
        Duration in seconds, or None if unable to determine
    """
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "quiet",
                "-print_format", "json",
                "-show_format",
                filepath
            ],
            capture_output=True,
            text=True,
            timeout=30
        )
        if result.returncode == 0:
            info = json.loads(result.stdout)
            return float(info["format"]["duration"])
    except (subprocess.TimeoutExpired, KeyError, json.JSONDecodeError, FileNotFoundError):
        pass
    return None


def get_video_size(filepath: str) -> Optional[Tuple[int, int]]:
    """
    Lấy (width, height) của luồng video đầu tiên bằng ffprobe.

    Returns:
        (width, height) tính bằng pixel, hoặc None nếu không xác định được
        (ví dụ file chỉ có audio).
    """
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "json",
                filepath,
            ],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            streams = json.loads(result.stdout).get("streams", [])
            if streams:
                return int(streams[0]["width"]), int(streams[0]["height"])
    except (subprocess.TimeoutExpired, KeyError, ValueError,
            json.JSONDecodeError, FileNotFoundError):
        pass
    return None


_SRT_TIME_RE = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)


def _srt_ts_to_seconds(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def parse_srt(path: str) -> List[Dict[str, Any]]:
    """
    Đọc file .srt thành danh sách segment ``{start, end, text}`` (giây).

    Dùng để nạp lại bản dịch/transcript đã soát tay (ví dụ SRT tiếng Trung do
    OCR sinh ra) làm nguồn cho pipeline, thay cho Whisper. Bỏ qua chỉ số dòng
    và gộp phần text nhiều dòng của mỗi block thành một chuỗi (cách nhau bởi
    khoảng trắng). Chấp nhận cả dấu ',' và '.' ở phần mili-giây.
    """
    with open(path, "r", encoding="utf-8-sig") as f:
        content = f.read()

    segments: List[Dict[str, Any]] = []
    # Tách theo dòng trống giữa các block cho bền với xuống dòng \r\n.
    for block in re.split(r"\n\s*\n", content.replace("\r\n", "\n").strip()):
        lines = block.strip().split("\n")
        if not lines:
            continue
        time_idx = None
        m = None
        for i, line in enumerate(lines):
            m = _SRT_TIME_RE.search(line)
            if m:
                time_idx = i
                break
        if m is None:
            continue
        start = _srt_ts_to_seconds(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _srt_ts_to_seconds(m.group(5), m.group(6), m.group(7), m.group(8))
        text = " ".join(l.strip() for l in lines[time_idx + 1:] if l.strip())
        if text:
            segments.append({"start": start, "end": end, "text": text})
    return segments


def format_duration(seconds: float) -> str:
    """
    Format duration in seconds to human-readable string.

    Args:
        seconds: Duration in seconds

    Returns:
        Formatted string like "1h 23m 45s"
    """
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)

    parts = []
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")

    return " ".join(parts)


def check_ffmpeg() -> bool:
    """
    Check if FFmpeg is installed and available in PATH.

    Returns:
        True if FFmpeg is available, False otherwise
    """
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True,
            text=True,
            timeout=10
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
