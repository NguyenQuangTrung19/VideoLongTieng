"""
VideoLongTieng CLI - Command line interface for video dubbing.

Usage:
    # Lồng tiếng video (full pipeline)
    python main.py dub --input video.mp4 --output dubbed.mp4

    # Chỉ tạo phụ đề
    python main.py subtitle --input video.mp4 --output subtitles.srt

    # Liệt kê giọng đọc VieNeu-TTS
    python main.py voices
"""

import argparse
import sys
import os
import io

# Fix Unicode encoding on Windows console (cp1252 -> utf-8)
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

from video_long_tieng.transcriber import VideoLongTieng
from video_long_tieng.pipeline import DubbingPipeline, ManualTranslationRequired
from video_long_tieng.utils import check_ffmpeg, format_duration, get_audio_duration


def create_parser() -> argparse.ArgumentParser:
    """Create and configure argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="VideoLongTieng",
        description="🎬 Công cụ lồng tiếng video sử dụng Whisper + VieNeu-TTS",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Lệnh cần thực hiện")

    # === DUB command ===
    dub_parser = subparsers.add_parser(
        "dub",
        help="Lồng tiếng video (full pipeline)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  %(prog)s --input movie.mp4 --output dubbed.mp4
  %(prog)s --input movie.mp4 --output dubbed.mp4 --voice "Bình An"
  %(prog)s --input movie.mp4 --output dubbed.mp4 --translation script_vi.txt
  %(prog)s --input movie.mp4 --output dubbed.mp4 --model medium --language en
        """
    )
    dub_parser.add_argument("--input", "-i", required=True, help="Video đầu vào")
    dub_parser.add_argument("--output", "-o", required=True, help="Video đầu ra (lồng tiếng)")
    dub_parser.add_argument(
        "--model", "-m", default="base",
        choices=VideoLongTieng.AVAILABLE_MODELS,
        help="Whisper model (mặc định: base)"
    )
    dub_parser.add_argument("--language", "-l", default=None, help="Ngôn ngữ gốc (auto-detect nếu bỏ trống)")
    dub_parser.add_argument("--voice", "-v", default=None, help="Giọng VieNeu-TTS (ví dụ: 'Bình An')")
    dub_parser.add_argument("--ref-audio", default=None, help="Audio tham chiếu để clone giọng (3-5s)")
    dub_parser.add_argument("--translation", "-t", default=None, help="File bản dịch thủ công (định dạng '[N] bản dịch')")
    dub_parser.add_argument(
        "--source", default="whisper", choices=["whisper", "ocr"],
        help="Nguồn text bước 1: whisper (nghe audio) hoặc ocr (đọc phụ đề CỨNG "
             "cháy trên hình — chính xác hơn cho video có sẵn sub). Mặc định: whisper"
    )
    dub_parser.add_argument(
        "--transcript-srt", default=None,
        help="File .srt tiếng gốc (vd bản OCR đã soát tay) dùng làm transcript, bỏ qua Whisper/OCR"
    )
    dub_parser.add_argument("--ocr-lang", default="ch", help="Ngôn ngữ OCR khi --source ocr (ch=Trung, japan, korean, en). Mặc định: ch")
    dub_parser.add_argument("--ocr-fps", type=float, default=3.0, help="Số khung/giây lấy mẫu khi OCR. Mặc định: 3")
    dub_parser.add_argument("--ocr-crop-top", type=float, default=0.72, help="Mép trên dải phụ đề theo tỷ lệ chiều cao (0..1). Mặc định: 0.72")
    dub_parser.add_argument("--ocr-crop-bottom", type=float, default=1.0, help="Mép dưới dải phụ đề theo tỷ lệ chiều cao (0..1). Mặc định: 1.0")
    dub_parser.add_argument(
        "--style", default="review",
        choices=["review", "narration", "casual", "literal"],
        help="Phong cách dịch: review (review phim), narration (thuyết minh), casual (Gen Z), literal (sát nghĩa). Mặc định: review"
    )
    dub_parser.add_argument(
        "--translate-engine", default="gemini",
        choices=["gemini", "manual"],
        help="Engine dịch: gemini (tự động) hoặc manual (xuất prompt để dịch bằng AI ngoài). Mặc định: gemini"
    )
    dub_parser.add_argument(
        "--tts-engine", default="vieneu", choices=["vieneu", "ausync"],
        help="Engine giọng đọc: vieneu (local, miễn phí) hoặc ausync (AusyncLab API, tính phí theo ký tự). Mặc định: vieneu"
    )
    dub_parser.add_argument("--ausync-key", default=None, help="AusyncLab API key (hoặc đặt biến môi trường AUSYNC_API_KEY)")
    dub_parser.add_argument("--ausync-voice-id", default=None, help="ID giọng AusyncLab (xem bằng lệnh 'voices --tts-engine ausync')")
    dub_parser.add_argument(
        "--ausync-model", default="fast", choices=["fast", "myna-1-turbo", "myna-1", "myna-2"],
        help="Model TTS AusyncLab (rẻ→đắt: fast 0.25, myna-1-turbo 0.5, myna-1/myna-2 1 credit/ký tự trên gói trả phí). Mặc định: fast"
    )
    dub_parser.add_argument("--gemini-key", default=None, help="Gemini API key (hoặc đặt biến môi trường GEMINI_API_KEY)")
    dub_parser.add_argument(
        "--gemini-keys", default=None,
        help="Nhiều Gemini API key phân cách bằng dấu phẩy (hoặc đặt GEMINI_API_KEYS=key1,key2,key3). Tự động xoay vòng khi hết quota."
    )
    dub_parser.add_argument(
        "--speed", "-s", type=float, default=1.0,
        help="Tốc độ đọc (0.5=chậm, 1.0=bình thường, 1.5=nhanh, 2.0=rất nhanh). Mặc định: 1.0"
    )
    dub_parser.add_argument(
        "--no-auto-fit", action="store_true",
        help="Tắt tự động điều chỉnh tốc độ để khớp timestamp gốc"
    )
    dub_parser.add_argument(
        "--max-fit-speed", type=float, default=1.25,
        help="Trần tốc độ khi auto-fit (thấp hơn = giọng tự nhiên hơn, tránh 'chipmunk'). Mặc định: 1.25"
    )
    dub_parser.add_argument(
        "--temperature", type=float, default=0.8,
        help="VieNeu temperature (0.6=ổn định/phẳng, 0.9=biểu cảm/kém ổn định). Mặc định: 0.8"
    )
    dub_parser.add_argument(
        "--emotion", default="natural", choices=["natural", "storytelling"],
        help="Sắc thái VieNeu: natural hoặc storytelling (CHỈ tác dụng với giọng đã clone). Mặc định: natural"
    )
    dub_parser.add_argument(
        "--no-keep-background", action="store_true",
        help="Thay sạch audio gốc (mặc định: giữ nhạc nền và duck dưới giọng đọc)"
    )
    dub_parser.add_argument(
        "--duck-db", type=float, default=10.0,
        help="Số dB hạ nhạc nền khi có thoại (vd: 15 để nền chìm hơn). Mặc định: 10"
    )
    dub_parser.add_argument(
        "--bg-gain-db", type=float, default=0.0,
        help="Chỉnh tổng âm lượng nhạc nền (số âm = nhỏ hơn, vd: -3). Mặc định: 0"
    )
    dub_parser.add_argument(
        "--voice-gain-db", type=float, default=0.0,
        help="Chỉnh thêm âm lượng giọng lồng tiếng (giọng đã được tự chuẩn hóa; "
             "số dương = to hơn, vd: 3). Mặc định: 0"
    )
    dub_parser.add_argument(
        "--sub-style", default="modern", choices=["modern", "box", "classic"],
        help="Kiểu phụ đề: modern (trắng viền đen, chuẩn phim), box (hộp tối mờ), "
             "classic (hộp vàng đục — che phụ đề gốc burn sẵn). Mặc định: modern"
    )
    dub_parser.add_argument(
        "--sub-align", default="center", choices=["left", "center", "right"],
        help="Canh ngang phụ đề: left, center, right. Mặc định: center"
    )
    dub_parser.add_argument(
        "--sub-y", type=float, default=None,
        help="Vị trí cạnh đáy phụ đề theo chiều cao video (0.0=mép trên, 1.0=mép dưới). Vd: 0.9"
    )
    dub_parser.add_argument(
        "--sub-font-scale", type=float, default=1.0,
        help="Hệ số cỡ chữ phụ đề so với mặc định (~6.5%% chiều cao video). Mặc định: 1.0"
    )
    dub_parser.add_argument("--logo", default=None, help="File ảnh logo/watermark overlay lên video (PNG khuyến nghị)")
    dub_parser.add_argument(
        "--logo-pos", default="0.02,0.02",
        help="Vị trí logo 'x,y' theo tỷ lệ video (0..1, tính từ góc trên-trái). Mặc định: 0.02,0.02"
    )
    dub_parser.add_argument(
        "--logo-scale", type=float, default=0.12,
        help="Chiều rộng logo theo tỷ lệ chiều rộng video (0..1). Mặc định: 0.12"
    )
    dub_parser.add_argument(
        "--logo-opacity", type=float, default=1.0,
        help="Độ đậm logo 0..1 (1 = rõ hoàn toàn). Mặc định: 1.0"
    )
    dub_parser.add_argument("--no-srt", action="store_true", help="Không xuất file SRT")
    dub_parser.add_argument("--no-burn-subs", action="store_true", help="Không burn phụ đề vào video (mặc định: có burn)")
    dub_parser.add_argument("--keep-temp", action="store_true", help="Giữ lại file tạm (segments audio, transcript...)")
    dub_parser.add_argument("--device", default=None, help="Device: 'cuda' hoặc 'cpu'")
    dub_parser.add_argument("--quiet", "-q", action="store_true", help="Chế độ im lặng")

    # === SUBTITLE command ===
    sub_parser = subparsers.add_parser(
        "subtitle",
        help="Tạo phụ đề từ video",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  %(prog)s --input video.mp4 --output subtitles.srt
  %(prog)s --input video.mp4 --output subtitles.vtt --format vtt
  %(prog)s --input-dir ./videos --output-dir ./subs --format srt
        """
    )
    sub_input = sub_parser.add_mutually_exclusive_group(required=True)
    sub_input.add_argument("--input", "-i", help="File audio/video đầu vào")
    sub_input.add_argument("--input-dir", help="Thư mục chứa files cần xử lý")
    sub_parser.add_argument("--output", "-o", help="File đầu ra")
    sub_parser.add_argument("--output-dir", default="output", help="Thư mục đầu ra (mặc định: ./output)")
    sub_parser.add_argument(
        "--model", "-m", default="base",
        choices=VideoLongTieng.AVAILABLE_MODELS,
        help="Whisper model (mặc định: base)"
    )
    sub_parser.add_argument("--language", "-l", default=None, help="Ngôn ngữ (auto-detect nếu bỏ trống)")
    sub_parser.add_argument("--task", default="transcribe", choices=["transcribe", "translate"],
                           help="Task: transcribe (phiên âm) hoặc translate (dịch sang EN)")
    sub_parser.add_argument("--format", "-f", default="srt", choices=["srt", "vtt", "txt"],
                           help="Định dạng đầu ra (mặc định: srt)")
    sub_parser.add_argument("--device", default=None, help="Device: 'cuda' hoặc 'cpu'")
    sub_parser.add_argument("--quiet", "-q", action="store_true", help="Chế độ im lặng")

    # === OCR-SUBS command ===
    ocr_parser = subparsers.add_parser(
        "ocr-subs",
        help="Trích phụ đề CỨNG (cháy trên hình) ra file .srt bằng OCR",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  %(prog)s -i video.mp4                       (xuất video.srt cạnh video)
  %(prog)s -i video.mp4 -o sub_zh.srt --ocr-lang ch
  %(prog)s -i video.mp4 --crop-top 0.80       (phụ đề nằm thấp hơn)

Sau khi soát/sửa file .srt, nạp lại làm nguồn dịch:
  python main.py dub -i video.mp4 -o out.mp4 --transcript-srt sub_zh.srt
        """
    )
    ocr_parser.add_argument("--input", "-i", required=True, help="Video có phụ đề cứng")
    ocr_parser.add_argument("--output", "-o", default=None, help="File .srt đầu ra (mặc định: cạnh video)")
    ocr_parser.add_argument("--ocr-lang", default="ch", help="Ngôn ngữ OCR (ch=Trung, japan, korean, en). Mặc định: ch")
    ocr_parser.add_argument("--ocr-fps", type=float, default=3.0, help="Số khung/giây lấy mẫu. Cao hơn = mượt/chậm. Mặc định: 3")
    ocr_parser.add_argument("--crop-top", type=float, default=0.72, help="Mép trên dải phụ đề (tỷ lệ chiều cao 0..1). Mặc định: 0.72")
    ocr_parser.add_argument("--crop-bottom", type=float, default=1.0, help="Mép dưới dải phụ đề (tỷ lệ chiều cao 0..1). Mặc định: 1.0")
    ocr_parser.add_argument("--crop-left", type=float, default=0.0, help="Mép trái dải phụ đề (tỷ lệ chiều rộng 0..1). Mặc định: 0.0")
    ocr_parser.add_argument("--crop-right", type=float, default=1.0, help="Mép phải dải phụ đề (tỷ lệ chiều rộng 0..1). Mặc định: 1.0")
    ocr_parser.add_argument("--min-conf", type=float, default=0.5, help="Ngưỡng tin cậy tối thiểu của box OCR. Mặc định: 0.5")
    ocr_parser.add_argument("--quiet", "-q", action="store_true", help="Chế độ im lặng")

    # === CLONE command ===
    clone_parser = subparsers.add_parser(
        "clone",
        help="Clone một giọng từ audio mẫu và lưu lại để dùng mãi về sau",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  %(prog)s --name "Giọng của tôi" --ref-audio my_voice.wav
  Sau đó dùng: python main.py dub -i video.mp4 -o out.mp4 --voice "Giọng của tôi"

Mẹo cắt 6s mẫu từ file có sẵn:
  ffmpeg -y -ss 30 -t 6 -i nguon.mp4 -vn -ac 1 -ar 24000 my_voice.wav
        """
    )
    clone_parser.add_argument("--name", "-n", required=True, help="Tên giọng (vd: 'Giọng của tôi')")
    clone_parser.add_argument("--ref-audio", "-r", required=True, help="File audio mẫu (3-10s, giọng rõ, không nhạc nền)")

    # === VOICES command ===
    voices_parser = subparsers.add_parser("voices", help="Liệt kê giọng đọc (preset + giọng đã clone)")
    voices_parser.add_argument(
        "--tts-engine", default="vieneu", choices=["vieneu", "ausync"],
        help="Liệt kê giọng của engine nào. Mặc định: vieneu"
    )
    voices_parser.add_argument("--ausync-key", default=None, help="AusyncLab API key (hoặc env AUSYNC_API_KEY)")

    # === DELETE-VOICE command ===
    del_voice_parser = subparsers.add_parser("delete-voice", help="Xóa một giọng đã clone")
    del_voice_parser.add_argument("name", help="Tên giọng cần xóa")

    # === STYLES command ===
    subparsers.add_parser("styles", help="Liệt kê phong cách dịch thuật có sẵn")

    return parser


def build_visual_config(args):
    """
    Build a VisualConfig from CLI args, or None when everything is default
    (None keeps the exact legacy subtitle placement).
    """
    from video_long_tieng.visual import VisualConfig, SubtitleVisual, LogoVisual

    has_sub_custom = (
        args.sub_align != "center"
        or args.sub_y is not None
        or abs(args.sub_font_scale - 1.0) > 1e-6
        or args.sub_style != "modern"
    )
    if not args.logo and not has_sub_custom:
        return None

    subtitle = SubtitleVisual(
        h_align=args.sub_align,
        y_frac=args.sub_y if args.sub_y is not None else 0.98,
        font_scale=args.sub_font_scale,
        style=args.sub_style,
    )

    logo = None
    if args.logo:
        if not os.path.isfile(args.logo):
            print(f"❌ Không tìm thấy file logo: {args.logo}")
            sys.exit(1)
        try:
            x_str, y_str = args.logo_pos.split(",")
            x_frac, y_frac = float(x_str), float(y_str)
        except ValueError:
            print(f"❌ --logo-pos không hợp lệ: '{args.logo_pos}' (định dạng: x,y — vd 0.02,0.02)")
            sys.exit(1)
        logo = LogoVisual(
            path=args.logo,
            x_frac=x_frac,
            y_frac=y_frac,
            width_frac=args.logo_scale,
            opacity=args.logo_opacity,
        )

    return VisualConfig(subtitle=subtitle, logo=logo)


def cmd_dub(args):
    """Execute the dub command."""
    auto_fit = not args.no_auto_fit
    keep_background = not args.no_keep_background
    visual = build_visual_config(args)
    style_names = {"review": "Review phim", "narration": "Thuyết minh", "casual": "Gen Z", "literal": "Sát nghĩa"}

    if not args.quiet:
        print("=" * 60)
        print("🎬 VideoLongTieng - Video Dubbing Pipeline")
        if args.transcript_srt:
            print(f"   Nguồn text: file .srt ({args.transcript_srt})")
        elif args.source == "ocr":
            print(f"   Nguồn text: OCR phụ đề cứng (lang={args.ocr_lang}, {args.ocr_fps:g} fps)")
        else:
            print(f"   Nguồn text: Whisper (model {args.model})")
        if args.tts_engine == "ausync":
            print(f"   Voice: AusyncLab {args.ausync_model} (voice_id: {args.ausync_voice_id or 'CHƯA CHỌN'})")
        else:
            print(f"   Voice: {args.voice or 'Mặc định'} (VieNeu-TTS)")
        print(f"   Dịch: {args.translate_engine.upper()} - {style_names.get(args.style, args.style)}")
        print(f"   Speed: {args.speed}x" + (f" (auto-fit ≤{args.max_fit_speed}x)" if auto_fit else ""))
        print(f"   VieNeu: temp={args.temperature}, emotion={args.emotion}")
        if keep_background:
            print(f"   Nhạc nền: GIỮ (duck {args.duck_db:.0f}dB"
                  + (f", tổng {args.bg_gain_db:+.0f}dB" if args.bg_gain_db else "") + ")")
        else:
            print("   Nhạc nền: THAY SẠCH")
        if visual:
            align_vi = {"left": "trái", "center": "giữa", "right": "phải"}
            print(f"   Visual: phụ đề canh {align_vi[visual.subtitle.h_align]}"
                  + (f", logo {os.path.basename(visual.logo.path)}" if visual.logo else ""))
        print(f"   Input: {args.input}")
        print(f"   Output: {args.output}")
        print("=" * 60)

    # Parse multi-keys from CLI
    api_keys = None
    if args.gemini_keys:
        api_keys = [k.strip() for k in args.gemini_keys.split(",") if k.strip()]

    pipeline = DubbingPipeline(
        whisper_model=args.model,
        voice=args.voice,
        ref_audio=args.ref_audio,
        device=args.device,
        speed=args.speed,
        auto_fit=auto_fit,
        max_fit_speed=args.max_fit_speed,
        temperature=args.temperature,
        emotion=args.emotion,
        keep_background=keep_background,
        duck_db=args.duck_db,
        bg_gain_db=args.bg_gain_db,
        voice_gain_db=args.voice_gain_db,
        translate_engine=args.translate_engine,
        translate_style=args.style,
        gemini_api_key=args.gemini_key,
        gemini_api_keys=api_keys,
        tts_engine=args.tts_engine,
        ausync_api_key=args.ausync_key,
        ausync_voice_id=args.ausync_voice_id,
        ausync_model=args.ausync_model,
        transcribe_source=args.source,
        ocr_lang=args.ocr_lang,
        ocr_sample_fps=args.ocr_fps,
        ocr_crop_top=args.ocr_crop_top,
        ocr_crop_bottom=args.ocr_crop_bottom,
    )

    try:
        results = pipeline.dub_video(
            input_video=args.input,
            output_video=args.output,
            translation_file=args.translation,
            transcript_srt=args.transcript_srt,
            language=args.language,
            keep_intermediate=args.keep_temp,
            export_srt=not args.no_srt,
            burn_subs=not args.no_burn_subs,
            visual=visual,
            verbose=not args.quiet,
        )
    except ManualTranslationRequired as exc:
        # Không phải lỗi — pipeline đang chờ bản dịch. In lệnh chạy tiếp cho tiện.
        print(f"\n👉 Sau khi có bản dịch, chạy lại:")
        print(
            f'   python main.py dub -i "{args.input}" -o "{args.output}" '
            f'-t "<file_ban_dich.txt>"'
        )
        raise SystemExit(2) from exc

    return results


def cmd_subtitle(args):
    """Execute the subtitle command."""
    if not args.quiet:
        print("=" * 60)
        print("📝 VideoLongTieng - Subtitle Generator")
        print(f"   Model: {args.model}")
        print(f"   Format: {args.format}")
        print("=" * 60)

    vlt = VideoLongTieng(model=args.model, device=args.device)

    if args.input:
        output_path = args.output
        if output_path is None:
            base_name = os.path.splitext(os.path.basename(args.input))[0]
            output_path = os.path.join(args.output_dir, f"{base_name}.{args.format}")

        vlt.process_file(
            input_path=args.input,
            output_path=output_path,
            output_format=args.format,
            task=args.task,
            language=args.language,
            verbose=not args.quiet,
        )
    elif args.input_dir:
        vlt.process_directory(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            output_format=args.format,
            task=args.task,
            language=args.language,
            verbose=not args.quiet,
        )


def cmd_ocr_subs(args):
    """Extract hard-burned subtitles from a video into an SRT file via OCR."""
    from video_long_tieng.ocr_subs import HardSubOCR
    from video_long_tieng.subtitle import SubtitleExporter
    from video_long_tieng.utils import ensure_dir

    output_path = args.output
    if output_path is None:
        output_path = os.path.splitext(args.input)[0] + ".srt"

    if not args.quiet:
        print("=" * 60)
        print("🔎 VideoLongTieng - OCR phụ đề cứng")
        print(f"   Input:  {args.input}")
        print(f"   Output: {output_path}")
        print(f"   Ngôn ngữ OCR: {args.ocr_lang} | lấy mẫu {args.ocr_fps:g} fps")
        print(f"   Dải phụ đề: dọc {args.crop_top:.0%}–{args.crop_bottom:.0%}, "
              f"ngang {args.crop_left:.0%}–{args.crop_right:.0%}")
        print("=" * 60)

    ocr = HardSubOCR(
        lang=args.ocr_lang, sample_fps=args.ocr_fps,
        crop_top=args.crop_top, crop_bottom=args.crop_bottom,
        crop_left=args.crop_left, crop_right=args.crop_right,
        min_confidence=args.min_conf,
    )
    result = ocr.transcribe(args.input, verbose=not args.quiet)

    segments = result["segments"]
    if not segments:
        print("⚠️ Không đọc được câu phụ đề nào. Thử chỉnh --crop-top/--crop-bottom "
              "cho khít dải phụ đề, hoặc hạ --min-conf.")
        sys.exit(1)

    ensure_dir(os.path.dirname(output_path))
    SubtitleExporter().to_srt(segments, output_path)
    print(f"\n✅ Đã xuất {len(segments)} câu phụ đề → {output_path}")
    print("\n👉 Soát/sửa file .srt rồi nạp làm nguồn dịch:")
    print(f'   python main.py dub -i "{args.input}" -o "output.mp4" '
          f'--transcript-srt "{output_path}"')


def cmd_clone(args):
    """Clone a voice from a reference clip and save it permanently."""
    from video_long_tieng.tts import VoiceGenerator

    print("=" * 60)
    print("🎤 VideoLongTieng - Clone giọng")
    print(f"   Tên: {args.name}")
    print(f"   Audio mẫu: {args.ref_audio}")
    print("=" * 60)

    if not os.path.isfile(args.ref_audio):
        print(f"❌ Không tìm thấy file audio mẫu: {args.ref_audio}")
        sys.exit(1)

    vg = VoiceGenerator()
    try:
        voice_id = vg.clone_voice(args.name, args.ref_audio)
    except Exception as e:
        print(f"❌ Clone thất bại: {e}")
        sys.exit(1)

    print(f"\n✅ Đã lưu giọng '{args.name}' (ID: {voice_id})")
    print("\nDùng giọng vừa clone:")
    print(f'  python main.py dub -i video.mp4 -o out.mp4 --voice "{args.name}"')


def cmd_delete_voice(args):
    """Delete a saved cloned voice."""
    from video_long_tieng.voice_library import VoiceLibrary

    lib = VoiceLibrary()
    if lib.remove(args.name):
        print(f"🗑️ Đã xóa giọng '{args.name}'")
    else:
        print(f"⚠️ Không tìm thấy giọng đã clone tên '{args.name}'")


def cmd_voices(args):
    """List available voices (VieNeu presets + clones, or AusyncLab account voices)."""
    from video_long_tieng.voice_library import VoiceLibrary

    if getattr(args, "tts_engine", "vieneu") == "ausync":
        from video_long_tieng.tts import VoiceGenerator
        vg = VoiceGenerator(tts_engine="ausync", ausync_api_key=args.ausync_key)
        voices = vg.list_voices()
        print("☁️ Giọng trên tài khoản AusyncLab:")
        print("-" * 40)
        for label, voice_id in voices:
            print(f"  🎙️ {label} (voice_id: {voice_id})")
        if not voices:
            print("  (trống — hãy tạo giọng ở dashboard ausynclab.io trước)")
        print(f"\nTổng: {len(voices)} giọng")
        print('\nSử dụng: python main.py dub -i video.mp4 -o out.mp4 '
              '--tts-engine ausync --ausync-voice-id <ID>')
        return

    # Custom cloned voices first — fast, no model load required
    custom = VoiceLibrary().list_voices()
    if custom:
        print("⭐ Giọng đã clone (của bạn):")
        print("-" * 40)
        for name, voice_id in custom:
            print(f"  🎤 {name} (ID: {voice_id})")
        print()

    print("🗣️ Giọng preset VieNeu-TTS:")
    print("-" * 40)

    from video_long_tieng.tts import VoiceGenerator
    vg = VoiceGenerator()
    voices = vg.list_voices()

    for label, voice_id in voices:
        print(f"  🎙️ {label} (ID: {voice_id})")

    print(f"\nTổng: {len(custom)} giọng clone + {len(voices)} giọng preset")
    print("\nSử dụng: python main.py dub --input video.mp4 --output out.mp4 --voice \"Bình An\"")
    print("Clone giọng mới: python main.py clone --name \"Tên\" --ref-audio mau.wav")


def cmd_styles(args):
    """List available translation styles."""
    from video_long_tieng.translator import Translator

    print("🎨 Phong cách dịch thuật có sẵn:")
    print("-" * 50)

    styles = Translator.list_styles()
    for style_id, info in styles.items():
        marker = " ⭐" if style_id == "review" else ""
        print(f"  📝 {style_id:<12} {info['name']}{marker}")
        print(f"     {info['description']}")
        print()

    print("Sử dụng: python main.py dub -i video.mp4 -o out.mp4 --style review")
    print("         python main.py dub -i video.mp4 -o out.mp4 --style casual")


def main():
    """Main entry point for CLI."""
    parser = create_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    # Check FFmpeg
    if args.command in ("dub", "subtitle", "ocr-subs") and not check_ffmpeg():
        print("❌ FFmpeg chưa được cài đặt!")
        print("📌 Cài đặt FFmpeg:")
        print("   Windows (Chocolatey): choco install ffmpeg")
        print("   Windows (Scoop):      scoop install ffmpeg")
        sys.exit(1)

    # Execute command
    if args.command == "dub":
        cmd_dub(args)
    elif args.command == "subtitle":
        cmd_subtitle(args)
    elif args.command == "ocr-subs":
        cmd_ocr_subs(args)
    elif args.command == "clone":
        cmd_clone(args)
    elif args.command == "delete-voice":
        cmd_delete_voice(args)
    elif args.command == "voices":
        cmd_voices(args)
    elif args.command == "styles":
        cmd_styles(args)


if __name__ == "__main__":
    main()

