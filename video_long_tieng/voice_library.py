"""
Voice Library - Persistent storage for cloned (custom) voices.

A cloned voice is stored as the VieNeu-TTS reference codes (a numpy array)
encoded once from a short reference clip. Saved voices persist on disk and can
be selected later by name, exactly like a preset voice.

Layout (default: <project>/voices/):
    voices/
        index.json          # id -> {name, file, created, source, shape}
        <id>.npy            # encoded reference codes for that voice
"""

import os
import re
import json
import unicodedata
from datetime import datetime
from typing import Optional, List, Dict, Any, Callable, Tuple

import numpy as np


def _slugify(name: str) -> str:
    """Turn a display name into a filesystem-safe id (ASCII, kebab-case)."""
    # Strip Vietnamese diacritics down to ASCII for a clean filename
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_name).strip("-").lower()
    return slug or "voice"


class VoiceLibrary:
    """Manage a set of cloned voices saved to disk."""

    def __init__(self, voices_dir: Optional[str] = None):
        """
        Args:
            voices_dir: Directory for stored voices. Defaults to a ``voices/``
                folder next to the project root so it persists across runs
                regardless of the current working directory.
        """
        if voices_dir is None:
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            voices_dir = os.path.join(project_root, "voices")
        self.voices_dir = voices_dir
        self.index_path = os.path.join(voices_dir, "index.json")

    # ---- index I/O ----

    def _load_index(self) -> Dict[str, Dict[str, Any]]:
        if not os.path.exists(self.index_path):
            return {}
        try:
            with open(self.index_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_index(self, index: Dict[str, Dict[str, Any]]) -> None:
        os.makedirs(self.voices_dir, exist_ok=True)
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)

    # ---- queries ----

    def list_voices(self) -> List[Tuple[str, str]]:
        """Return a list of (display_name, id) for all saved voices."""
        index = self._load_index()
        return [(meta["name"], vid) for vid, meta in sorted(index.items())]

    def resolve(self, name_or_id: str) -> Optional[str]:
        """Return the voice id for a given id or display name, or None."""
        if not name_or_id:
            return None
        index = self._load_index()
        if name_or_id in index:
            return name_or_id
        target = str(name_or_id).strip().lower()
        for vid, meta in index.items():
            if meta.get("name", "").strip().lower() == target:
                return vid
        return None

    def exists(self, name_or_id: str) -> bool:
        return self.resolve(name_or_id) is not None

    def get_meta(self, name_or_id: str) -> Optional[Dict[str, Any]]:
        vid = self.resolve(name_or_id)
        if vid is None:
            return None
        return self._load_index().get(vid)

    def get_codes(self, name_or_id: str) -> np.ndarray:
        """Load the saved reference codes for a voice."""
        vid = self.resolve(name_or_id)
        if vid is None:
            raise KeyError(f"Giọng '{name_or_id}' không tồn tại trong thư viện.")
        meta = self._load_index()[vid]
        npy_path = os.path.join(self.voices_dir, meta["file"])
        if not os.path.exists(npy_path):
            raise FileNotFoundError(f"File mã giọng bị thiếu: {npy_path}")
        return np.load(npy_path)

    # ---- mutations ----

    def add_voice(
        self,
        name: str,
        ref_audio: str,
        encoder: Callable[[str], np.ndarray],
        source: Optional[str] = None,
    ) -> str:
        """
        Clone and save a new voice.

        Args:
            name: Display name for the voice (Vietnamese OK).
            ref_audio: Path to the reference audio clip (3-10s, clean speech).
            encoder: Callable that encodes an audio path into reference codes,
                e.g. ``tts.encode_reference``.
            source: Optional label for where the clip came from.

        Returns:
            The id of the saved voice.
        """
        name = name.strip()
        if not name:
            raise ValueError("Tên giọng không được để trống.")
        if not os.path.exists(ref_audio):
            raise FileNotFoundError(f"File audio mẫu không tồn tại: {ref_audio}")

        codes = np.asarray(encoder(ref_audio))

        index = self._load_index()

        # Reuse the id if a voice with this exact name already exists (overwrite),
        # otherwise pick a unique slug.
        existing_id = self.resolve(name)
        if existing_id is not None:
            vid = existing_id
        else:
            base = _slugify(name)
            vid = base
            n = 2
            while vid in index:
                vid = f"{base}-{n}"
                n += 1

        os.makedirs(self.voices_dir, exist_ok=True)
        npy_path = os.path.join(self.voices_dir, f"{vid}.npy")
        np.save(npy_path, codes)

        index[vid] = {
            "name": name,
            "file": f"{vid}.npy",
            "created": datetime.now().isoformat(timespec="seconds"),
            "source": source or os.path.basename(str(ref_audio)),
            "shape": list(codes.shape),
        }
        self._save_index(index)
        return vid

    def remove(self, name_or_id: str) -> bool:
        """Delete a saved voice. Returns True if something was removed."""
        vid = self.resolve(name_or_id)
        if vid is None:
            return False
        index = self._load_index()
        meta = index.pop(vid, None)
        if meta:
            npy_path = os.path.join(self.voices_dir, meta["file"])
            if os.path.exists(npy_path):
                try:
                    os.remove(npy_path)
                except OSError:
                    pass
        self._save_index(index)
        return True
