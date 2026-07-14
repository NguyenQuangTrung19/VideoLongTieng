"""
Subtitle module - Handles export to SRT, VTT, TXT, and ASS formats.
Supports styled ASS subtitles with background blur for video burning.
"""

from typing import List, Dict, Any, Optional


class SubtitleExporter:
    """Export transcription segments to various subtitle formats."""

    @staticmethod
    def _format_timestamp_srt(seconds: float) -> str:
        """
        Convert seconds to SRT timestamp format: HH:MM:SS,mmm

        Args:
            seconds: Time in seconds

        Returns:
            Formatted timestamp string
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds - int(seconds)) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    @staticmethod
    def _format_timestamp_vtt(seconds: float) -> str:
        """
        Convert seconds to WebVTT timestamp format: HH:MM:SS.mmm

        Args:
            seconds: Time in seconds

        Returns:
            Formatted timestamp string
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds - int(seconds)) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

    @staticmethod
    def _format_timestamp_ass(seconds: float) -> str:
        """
        Convert seconds to ASS timestamp format: H:MM:SS.cc (centiseconds)

        Args:
            seconds: Time in seconds

        Returns:
            Formatted timestamp string
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        centis = int((seconds - int(seconds)) * 100)
        return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"

    def to_srt(self, segments: List[Dict[str, Any]], output_path: str) -> None:
        """
        Export segments to SRT (SubRip) format.

        Args:
            segments: List of transcription segments from Whisper
            output_path: Path to save the SRT file
        """
        with open(output_path, "w", encoding="utf-8") as f:
            for i, segment in enumerate(segments, start=1):
                start = self._format_timestamp_srt(segment["start"])
                end = self._format_timestamp_srt(segment["end"])
                text = segment["text"].strip()

                f.write(f"{i}\n")
                f.write(f"{start} --> {end}\n")
                f.write(f"{text}\n\n")

    def to_vtt(self, segments: List[Dict[str, Any]], output_path: str) -> None:
        """
        Export segments to WebVTT format.

        Args:
            segments: List of transcription segments from Whisper
            output_path: Path to save the VTT file
        """
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n")

            for i, segment in enumerate(segments, start=1):
                start = self._format_timestamp_vtt(segment["start"])
                end = self._format_timestamp_vtt(segment["end"])
                text = segment["text"].strip()

                f.write(f"{i}\n")
                f.write(f"{start} --> {end}\n")
                f.write(f"{text}\n\n")

    @staticmethod
    def to_txt(text: str, output_path: str) -> None:
        """
        Export full transcription text to a plain text file.

        Args:
            text: Full transcription text
            output_path: Path to save the text file
        """
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text.strip())
            f.write("\n")

    def to_ass(
        self,
        segments: List[Dict[str, Any]],
        output_path: str,
        video_width: int = 1920,
        video_height: int = 1080,
        font_name: str = "Arial",
        font_size: int = 48,
        primary_color: str = "&H00000000",
        outline_color: str = "&H00000000",
        back_color: str = "&H00CDF3FF",
        outline_width: int = 1,
        shadow_depth: int = 0,
        margin_v: int = 20,
        border_style: int = 4,
        blur_edges: int = 2,
        alignment: int = 2,
        margin_l: int = 40,
        margin_r: int = 40,
    ) -> None:
        """
        Export segments to ASS (Advanced SubStation Alpha) format with styled subtitles.

        Default style: Black text on a soft warm yellow background
        with slight transparency and subtle blur. Easy to read on any video.

        ASS Color format: &HAABBGGRR
            - AA = alpha (00=opaque, FF=transparent)
            - BB, GG, RR = blue, green, red

        Args:
            segments: List of segments with 'start', 'end', 'text'
            output_path: Path to save the ASS file
            video_width: Video width in pixels
            video_height: Video height in pixels
            font_name: Font family name
            font_size: Font size in pixels
            primary_color: Text color in ASS format (&HAABBGGRR)
            outline_color: Outline/border color in ASS format
            back_color: Background box color in ASS format (alpha for transparency)
            outline_width: Outline thickness in pixels
            shadow_depth: Shadow depth in pixels
            margin_v: Vertical margin in pixels from bottom
            border_style: 1=outline+shadow, 3=opaque box, 4=opaque box + outline
            blur_edges: Edge blur strength (0=none, higher=more blur)
            alignment: ASS numpad alignment (1=bottom-left, 2=bottom-center,
                       3=bottom-right; text anchors to its bottom edge so a large
                       margin_v can place it anywhere vertically)
            margin_l: Left margin in pixels (wrap width boundary)
            margin_r: Right margin in pixels (wrap width boundary)
        """
        with open(output_path, "w", encoding="utf-8-sig") as f:
            # Script Info section
            f.write("[Script Info]\n")
            f.write("Title: VideoLongTieng Subtitles\n")
            f.write("ScriptType: v4.00+\n")
            f.write(f"PlayResX: {video_width}\n")
            f.write(f"PlayResY: {video_height}\n")
            f.write("ScaledBorderAndShadow: yes\n")
            f.write("YCbCr Matrix: TV.709\n")
            f.write("\n")

            # Styles section
            # Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour,
            #         OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut,
            #         ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow,
            #         Alignment, MarginL, MarginR, MarginV, Encoding
            f.write("[V4+ Styles]\n")
            f.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                    "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding\n")
            f.write(
                f"Style: Default,{font_name},{font_size},"
                f"{primary_color},&H000000FF,"
                f"{outline_color},{back_color},"
                f"-1,0,0,0,"       # Bold=yes, Italic/Underline/StrikeOut=no
                f"100,100,0,0,"    # ScaleX=100%, ScaleY=100%, Spacing=0, Angle=0
                f"{border_style},{outline_width},{shadow_depth},"
                f"{alignment},"    # Alignment (numpad; default 2 = bottom center)
                f"{margin_l},{margin_r},{margin_v},"  # MarginL, MarginR, MarginV
                f"1\n"             # Encoding=1 (default)
            )
            f.write("\n")

            # Events section
            f.write("[Events]\n")
            f.write("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

            for segment in segments:
                start = self._format_timestamp_ass(segment["start"])
                end = self._format_timestamp_ass(segment["end"])
                text = segment["text"].strip()

                if not text:
                    continue

                # Add blur edge override tag if needed
                if blur_edges > 0:
                    text = f"{{\\be{blur_edges}}}{text}"

                f.write(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}\n")

        print(f"📝 Đã tạo ASS subtitle: {output_path}")

