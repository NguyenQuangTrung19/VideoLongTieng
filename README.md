# VideoLongTieng 🎬🎙️

Công cụ **lồng tiếng tự động** cho video sử dụng OpenAI Whisper + VieNeu-TTS.
Phù hợp cho review phim, lồng tiếng clip nước ngoài sang tiếng Việt.

## Pipeline

```
Video gốc → Whisper (STT) → Dịch thuật → VieNeu-TTS → Video lồng tiếng
```

## Tính năng

- 🎙️ **Speech-to-Text**: Nhận dạng giọng nói với Whisper (đa ngôn ngữ)
- 🌐 **Dịch thuật**: Gemini AI (tự động) hoặc dịch thủ công — app xuất sẵn prompt
  kèm ngân sách âm tiết để bạn dán vào một AI bất kỳ rồi nạp bản dịch về
- 🔊 **TTS tiếng Việt**: Giọng đọc chất lượng cao với VieNeu-TTS v3 Turbo (48kHz)
- 🎞️ **Ghép video**: Thay thế audio gốc bằng giọng Việt
- 📝 **Phụ đề**: Xuất SRT/VTT với timestamp chính xác
- 🗣️ **Nhiều giọng**: Chọn giọng preset hoặc clone giọng từ audio 3-5s
- 🎨 **Chỉnh Visual**: Kéo thả vị trí phụ đề (trái/giữa/phải + độ cao), cỡ chữ,
  thêm logo/watermark (vị trí, kích thước, độ mờ) trên preview trước khi render

## Yêu cầu

- Python 3.8+
- FFmpeg
- GPU với CUDA (khuyến nghị, không bắt buộc)

## Cài đặt

```bash
cd VideoLongTieng

# Tạo virtual environment
python -m venv venv
venv\Scripts\activate  # Windows

# Cài đặt dependencies
pip install -r requirements.txt
```

## Sử dụng

### 1. Lồng tiếng video (Full Pipeline)

```bash
# Lồng tiếng cơ bản
python main.py dub --input movie.mp4 --output dubbed.mp4

# Chọn giọng đọc
python main.py dub -i movie.mp4 -o dubbed.mp4 --voice "Bình An"

# Dùng bản dịch thủ công
python main.py dub -i movie.mp4 -o dubbed.mp4 --translation script_vi.txt

# Model chính xác hơn + chỉ định ngôn ngữ
python main.py dub -i movie.mp4 -o dubbed.mp4 --model medium --language en

# Giọng lồng tiếng được tự chuẩn hóa âm lượng; chỉnh thêm nếu cần
python main.py dub -i movie.mp4 -o dubbed.mp4 --voice-gain-db 3
```

### 2. Chỉnh visual: vị trí phụ đề & logo

Trong **app GUI**: chọn video → bấm nút **🎨 Visual** → kéo thả ô phụ đề và logo
trực tiếp trên khung hình đầu video, chỉnh cỡ chữ / kích thước / độ mờ logo →
Áp dụng → Bắt đầu lồng tiếng. Cấu hình dùng tỷ lệ nên áp dụng được cho cả batch.

Từ **CLI**:

```bash
# Phụ đề canh trái, cách đáy 20% chiều cao, chữ to hơn 20%
python main.py dub -i in.mp4 -o out.mp4 --sub-align left --sub-y 0.8 --sub-font-scale 1.2

# Thêm logo góc phải-trên, rộng 10% video, mờ 60%
python main.py dub -i in.mp4 -o out.mp4 --logo logo.png --logo-pos 0.85,0.05 --logo-scale 0.1 --logo-opacity 0.6
```

| Tùy chọn | Ý nghĩa | Mặc định |
|----------|---------|----------|
| `--sub-style` | Kiểu phụ đề: `modern` (trắng viền đen, chuẩn phim), `box` (hộp tối mờ), `classic` (hộp vàng đục — che phụ đề gốc burn sẵn) | `modern` |
| `--sub-align` | Canh ngang phụ đề: `left` / `center` / `right` | `center` |
| `--sub-y` | Vị trí cạnh đáy phụ đề (0.0 = mép trên, 1.0 = mép dưới) | `0.98` |
| `--sub-font-scale` | Hệ số cỡ chữ so với mặc định (~6.5% chiều cao video) | `1.0` |
| `--logo` | File ảnh logo/watermark (PNG trong suốt khuyến nghị) | — |
| `--logo-pos` | Vị trí `x,y` góc trên-trái logo theo tỷ lệ video | `0.02,0.02` |
| `--logo-scale` | Chiều rộng logo theo tỷ lệ chiều rộng video | `0.12` |
| `--logo-opacity` | Độ đậm logo 0..1 | `1.0` |

### 3. Chỉ tạo phụ đề

```bash
python main.py subtitle --input video.mp4 --output subtitles.srt
python main.py subtitle --input video.mp4 --output subtitles.vtt --format vtt
```

### 4. Clone giọng và dùng lại mãi về sau

Clone một giọng từ clip mẫu (3-10s), đặt tên, lưu vĩnh viễn rồi chọn lại như giọng preset:

```bash
# Tạo & lưu giọng
python main.py clone --name "Giọng của tôi" --ref-audio my_voice.wav

# Dùng giọng đã clone (chọn theo tên)
python main.py dub -i video.mp4 -o out.mp4 --voice "Giọng của tôi"

# Xóa giọng đã clone
python main.py delete-voice "Giọng của tôi"
```

Mẹo cắt 6 giây mẫu từ file có sẵn (mono, sạch):

```bash
ffmpeg -y -ss 30 -t 6 -i nguon.mp4 -vn -ac 1 -ar 24000 my_voice.wav
```

Giọng đã clone được lưu trong thư mục `voices/` và cũng xuất hiện trong app GUI
(nút 🎤＋ cạnh ô chọn giọng để clone ngay trên giao diện).

### 5. Xem giọng đọc có sẵn

```bash
python main.py voices   # liệt kê giọng đã clone + giọng preset
```

### Python API

```python
from video_long_tieng import DubbingPipeline

# Lồng tiếng một lệnh
pipeline = DubbingPipeline(whisper_model="base", voice="Bình An")
results = pipeline.dub_video("movie.mp4", "dubbed.mp4")

# Với bản dịch thủ công
results = pipeline.dub_video(
    "movie.mp4", "dubbed.mp4",
    translation_file="script_vi.txt"
)
```

## Cấu trúc dự án

```
VideoLongTieng/
├── main.py                     # CLI entry point
├── video_long_tieng/           # Package chính
│   ├── __init__.py
│   ├── transcriber.py          # Whisper speech-to-text
│   ├── translator.py           # Gemini AI + dịch thủ công
│   ├── tts.py                  # VieNeu-TTS voice generation
│   ├── mixer.py                # FFmpeg video + audio mixing
│   ├── pipeline.py             # Full dubbing pipeline
│   ├── subtitle.py             # SRT/VTT export
│   ├── visual.py               # Cấu hình visual (vị trí phụ đề, logo)
│   └── utils.py                # Utility functions
├── input/                      # Video đầu vào
├── output/                     # Video đầu ra
├── requirements.txt
└── README.md
```

## Models

### Whisper (Speech-to-Text)
| Model  | VRAM   | Tốc độ | Độ chính xác |
|--------|--------|--------|-------------|
| tiny   | ~1 GB  | ~10x   | Thấp        |
| base   | ~1 GB  | ~7x    | Trung bình  |
| small  | ~2 GB  | ~4x    | Khá         |
| medium | ~5 GB  | ~2x    | Cao         |
| large  | ~10 GB | 1x     | Rất cao     |

### VieNeu-TTS (Text-to-Speech)
- **v3 Turbo**: 48kHz, chạy CPU/GPU, voice cloning, emotion cues
- Giọng preset: Bình An, Xuân Vĩnh, Ngọc Linh, ...

## License

MIT
