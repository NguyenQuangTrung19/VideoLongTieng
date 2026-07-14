"""
AusyncLab client - Text-to-Speech qua API đám mây (https://docs.ausynclab.io).

Dùng làm backend tổng hợp giọng thay cho VieNeu-TTS chạy local. Chỉ lo phần
"text vào, file WAV ra"; toàn bộ logic speed/auto-fit/trim silence vẫn nằm ở
``VoiceGenerator`` nên hai backend cho ra cùng một hình dạng kết quả.

Lưu ý về thiết kế API của họ:
- ``POST /text-to-speech`` chỉ trả về ``audio_id``, việc tổng hợp chạy nền.
- Tài liệu bắt buộc ``callback_url``, nhưng app desktop không có endpoint công
  khai để nhận callback. Ta vẫn gửi trường đó (cho qua validate) rồi POLL
  ``GET /speech/{audio_id}`` tới khi xong — không phụ thuộc callback.
- Tính phí theo KÝ TỰ. Mỗi lần chạy lại một video là tốn credit thật.
"""

import os
import time
from typing import Any, Dict, List, Optional

import requests


class AusyncError(RuntimeError):
    """Gọi API AusyncLab thất bại (mạng, xác thực, hết credit, job FAILED...)."""


class AusyncClient:
    """
    Client tối giản cho Text-to-Speech của AusyncLab.

    Usage:
        client = AusyncClient(api_key="...", voice_id="...", model_name="myna-2")
        client.synthesize("Xin chào", "out.wav")
    """

    BASE_URL = "https://api.ausynclab.io/api/v1"

    # BỐN model. Trang docs/tts chỉ liệt kê ba; 'fast' không có trong tài liệu
    # nhưng API chấp nhận (xác minh qua lỗi 422: "Input should be 'myna-1',
    # 'myna-1-turbo', 'myna-2' or 'fast'"). Giá theo trang pricing, credit/ký tự:
    #   fast          0.25 (trả phí) / 1  (free)   ← rẻ nhất
    #   myna-1-turbo  0.5             / 2          "Myna v1 Pro Fast"
    #   myna-1        1               / 3          "Myna v1 Legacy"
    #   myna-2        1               / 10         "Myna v2", đa ngôn ngữ
    MODELS = ("fast", "myna-1-turbo", "myna-1", "myna-2")
    DEFAULT_MODEL = "fast"

    # API chỉ nhận speed 0.75–1.25. Ta LUÔN xin 1.0 và để ffmpeg atempo trong
    # VoiceGenerator co giãn — nhờ vậy auto_fit vẫn ép được tới max_fit_speed
    # 1.5 như baseline VieNeu, không bị trần 1.25 của API chặn.
    _SYNTH_SPEED = 1.0

    # Trạng thái job. API thật trả "IN_PROGRESS" khi đang chạy và "SUCCEED" khi
    # xong (tài liệu có chỗ ghi "SUCCEEDED"), nên chấp nhận cả hai biến thể.
    # Mọi state lạ khác đều coi là "đang chạy" → cứ poll tiếp, không bỏ cuộc sớm.
    _DONE_STATES = {"SUCCEED", "SUCCEEDED", "SUCCESS", "COMPLETED"}
    _FAIL_STATES = {"FAILED", "FAILURE", "ERROR", "CANCELLED"}

    def __init__(
        self,
        api_key: Optional[str] = None,
        voice_id: Optional[str] = None,
        model_name: str = DEFAULT_MODEL,
        language: str = "vi",
        poll_interval: float = 2.0,
        timeout: float = 300.0,
        callback_url: str = "https://example.com/ausync-callback",
    ):
        """
        Args:
            api_key: Khóa API. Đọc env ``AUSYNC_API_KEY`` nếu bỏ trống.
            voice_id: ID giọng lấy từ ``list_voices()`` hoặc dashboard.
            model_name: Một trong ``MODELS``.
            language: Mã ngôn ngữ đích (mặc định 'vi').
            poll_interval: Giây giữa hai lần hỏi trạng thái job.
            timeout: Bỏ cuộc sau bao nhiêu giây chờ MỘT segment. Đo thực tế: một
                câu ~30 ký tự mất 10s khi hàng đợi rỗng, 75s khi job phải xếp
                hàng — nên để rộng, đừng hạ xuống dưới ~120s.
            callback_url: Chỉ để thỏa validate của API — ta không nhận callback.
        """
        self.api_key = api_key or os.environ.get("AUSYNC_API_KEY", "")
        if not self.api_key:
            raise AusyncError(
                "Thiếu AusyncLab API key. Thêm vào Cài đặt hoặc đặt biến môi "
                "trường AUSYNC_API_KEY (lấy key ở dashboard ausynclab.io)."
            )
        if model_name not in self.MODELS:
            raise AusyncError(
                f"Model '{model_name}' không hợp lệ. Chọn một trong: {', '.join(self.MODELS)}"
            )

        self.voice_id = voice_id
        self.model_name = model_name
        self.language = language
        self.poll_interval = poll_interval
        self.timeout = timeout
        self.callback_url = callback_url

    @property
    def _headers(self) -> Dict[str, str]:
        return {"X-API-Key": self.api_key, "accept": "application/json"}

    def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        url = f"{self.BASE_URL}{path}"
        try:
            resp = requests.request(
                method, url, headers=self._headers, timeout=30, **kwargs
            )
        except requests.RequestException as exc:
            raise AusyncError(f"Không gọi được AusyncLab ({url}): {exc}") from exc

        if resp.status_code == 401 or resp.status_code == 403:
            raise AusyncError("AusyncLab từ chối API key (401/403). Kiểm tra lại key.")
        if resp.status_code >= 400:
            raise AusyncError(
                f"AusyncLab trả lỗi {resp.status_code} cho {method} {path}: {resp.text[:300]}"
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise AusyncError(f"AusyncLab trả về phản hồi không phải JSON: {resp.text[:200]}") from exc

    def list_voices(self) -> List[tuple]:
        """
        Liệt kê giọng khả dụng trên tài khoản.

        Returns:
            List các tuple ``(nhãn hiển thị, voice_id)``.
        """
        data = self._request("GET", "/voices/list")
        voices = data.get("result") or data.get("data") or data
        if isinstance(voices, dict):
            voices = voices.get("voices", [])

        out: List[tuple] = []
        for v in voices or []:
            if not isinstance(v, dict):
                continue
            vid = v.get("id") or v.get("voice_id")
            if not vid:
                continue
            bits = [str(v.get("name", vid))]
            if v.get("gender"):
                bits.append(str(v["gender"]).lower())
            if v.get("use_case"):
                bits.append(str(v["use_case"]).lower().replace("_", " "))
            # voice_id giữ nguyên kiểu int như API trả về — body của
            # text-to-speech yêu cầu số nguyên, gửi chuỗi sẽ bị từ chối.
            out.append((" · ".join(bits), vid))
        return out

    @staticmethod
    def _coerce_voice_id(voice_id: Any) -> Any:
        """API đòi voice_id kiểu int; chấp nhận cả chuỗi số từ CLI/config cũ."""
        if isinstance(voice_id, str) and voice_id.strip().isdigit():
            return int(voice_id.strip())
        return voice_id

    def _create_job(self, text: str, audio_name: str) -> str:
        payload = {
            "audio_name": audio_name,
            "text": text,
            "voice_id": self._coerce_voice_id(self.voice_id),
            "callback_url": self.callback_url,
            "model_name": self.model_name,
            "speed": self._SYNTH_SPEED,
            "language": self.language,
        }
        data = self._request("POST", "/speech/text-to-speech", json=payload)
        result = data.get("result") or {}
        audio_id = result.get("audio_id") or data.get("audio_id")
        if audio_id is None:
            raise AusyncError(f"AusyncLab không trả về audio_id: {str(data)[:300]}")
        return str(audio_id)

    def _await_audio_url(self, audio_id: str) -> str:
        """Poll tới khi job xong; trả về URL tải audio."""
        deadline = time.time() + self.timeout
        last_state = "?"
        while time.time() < deadline:
            data = self._request("GET", f"/speech/{audio_id}")
            result = data.get("result") or data
            last_state = str(result.get("state", "")).upper()

            if last_state in self._DONE_STATES:
                url = result.get("audio_url")
                if not url:
                    raise AusyncError(f"Job {audio_id} báo xong nhưng thiếu audio_url.")
                return url
            if last_state in self._FAIL_STATES:
                raise AusyncError(
                    f"AusyncLab tổng hợp thất bại (job {audio_id}, state={last_state})."
                )
            time.sleep(self.poll_interval)

        raise AusyncError(
            f"Hết {self.timeout:.0f}s chờ AusyncLab (job {audio_id}, state cuối={last_state})."
        )

    def _download(self, url: str, output_path: str) -> None:
        try:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise AusyncError(f"Không tải được audio từ AusyncLab: {exc}") from exc
        with open(output_path, "wb") as f:
            f.write(resp.content)

    def synthesize(self, text: str, output_path: str) -> str:
        """
        Tổng hợp ``text`` thành file WAV tại ``output_path``.

        Audio về có thể là mp3/wav tùy job; luôn chuẩn hóa sang WAV để phần
        auto-fit (pydub + ffmpeg atempo) phía sau xử lý đồng nhất.
        """
        if not self.voice_id:
            raise AusyncError(
                "Chưa chọn giọng AusyncLab (voice_id). Bấm 'Tải lại giọng' để "
                "lấy danh sách giọng từ tài khoản của bạn."
            )

        audio_name = os.path.splitext(os.path.basename(output_path))[0]
        audio_id = self._create_job(text, audio_name)
        url = self._await_audio_url(audio_id)

        # Đuôi file tạm phải là thứ pydub KHÔNG nhận ra: ".raw"/".pcm" bị hiểu là
        # PCM không header và đòi sample_width, còn ".wav" thì bỏ qua ffmpeg. Đuôi
        # lạ buộc pydub gọi ffmpeg tự dò định dạng thật (mp3 hay wav đều xong).
        tmp_path = output_path + ".ausync-dl"
        self._download(url, tmp_path)
        try:
            from pydub import AudioSegment

            AudioSegment.from_file(tmp_path).export(output_path, format="wav")
        finally:
            # Đừng để lỗi dọn dẹp che mất lỗi tổng hợp thật sự bên trên.
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return output_path
