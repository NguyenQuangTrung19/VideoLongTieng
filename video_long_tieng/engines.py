"""
Translation Engines - Pluggable LLM providers for translation.

All providers use OpenAI-compatible chat completion APIs, so adding
a new provider is as simple as specifying base_url + api_key + model.

Supported providers (all free tier, no credit card):
  - Groq:       Llama 3.3 70B  — 1000 req/day, 30 RPM
  - OpenRouter:  Free models    — 200 req/day, 20 RPM
  - Cerebras:   Llama 3.1 / Qwen — 14400 req/day, 1M tokens/day
  - Mistral:    Mistral Small  — 1 req/sec
  - Ollama:     Local LLM      — No API key, unlimited, runs on your machine
  - Gemini:     gemini-2.5-flash (via google-genai SDK, separate handling)
"""

import os
import time
import re
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass, field


@dataclass
class ProviderConfig:
    """Configuration for an LLM provider."""
    name: str
    base_url: str
    model: str
    env_key: str                      # Environment variable name for API key
    env_keys: str = ""                # Env var for multiple keys (comma-separated)
    rate_limit_delay: float = 2.0     # Seconds between requests
    max_retries: int = 3
    priority: int = 0                 # Lower = higher priority


# ============================================================
# Pre-configured providers (sorted by translation quality)
# ============================================================

PROVIDERS: Dict[str, ProviderConfig] = {
    "groq": ProviderConfig(
        name="Groq",
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.3-70b-versatile",
        env_key="GROQ_API_KEY",
        rate_limit_delay=2.5,  # 30 RPM = ~2s per request
        priority=1,
    ),
    "openrouter": ProviderConfig(
        name="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        model="openrouter/auto",  # Auto-selects best free model
        env_key="OPENROUTER_API_KEY",
        rate_limit_delay=3.5,  # 20 RPM
        priority=2,
    ),
    "cerebras": ProviderConfig(
        name="Cerebras",
        base_url="https://api.cerebras.ai/v1",
        model="llama-3.3-70b",
        env_key="CEREBRAS_API_KEY",
        rate_limit_delay=2.0,
        priority=3,
    ),
    "mistral": ProviderConfig(
        name="Mistral",
        base_url="https://api.mistral.ai/v1",
        model="mistral-small-latest",
        env_key="MISTRAL_API_KEY",
        rate_limit_delay=1.5,  # 1 RPS
        priority=4,
    ),
}

# Default Ollama config (not in PROVIDERS dict since it doesn't use env-key detection)
OLLAMA_DEFAULT_CONFIG = ProviderConfig(
    name="Ollama (Local)",
    base_url="http://localhost:11434/v1",
    model="qwen2.5:7b",
    env_key="",  # No API key needed
    rate_limit_delay=0.0,  # Local, no rate limit
    max_retries=2,
    priority=0,  # Highest priority when explicitly selected
)


class LLMProvider:
    """
    A single LLM provider using OpenAI-compatible API.

    Handles API calls, retries, and quota detection. Each provider
    instance manages one API key.
    """

    def __init__(self, config: ProviderConfig, api_key: str):
        self.config = config
        self.api_key = api_key
        self._client = None
        self.exhausted_at: Optional[float] = None  # Timestamp when quota hit

    @property
    def client(self):
        """Lazy-load OpenAI client."""
        if self._client is None:
            from openai import OpenAI
            extra_headers = {}
            # OpenRouter requires HTTP-Referer header
            if "openrouter" in self.config.base_url:
                extra_headers["HTTP-Referer"] = "https://github.com/VideoLongTieng"
                extra_headers["X-Title"] = "VideoLongTieng"
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.config.base_url,
                default_headers=extra_headers if extra_headers else None,
            )
        return self._client

    @property
    def is_available(self) -> bool:
        """Check if this provider is available (not exhausted or cooled down)."""
        if self.exhausted_at is None:
            return True
        # 65-second cooldown
        if time.time() - self.exhausted_at >= 65:
            self.exhausted_at = None
            self._client = None  # Fresh client after cooldown
            return True
        return False

    def mark_exhausted(self):
        """Mark this provider as temporarily exhausted."""
        self.exhausted_at = time.time()
        masked = self.api_key[:8] + "..."
        print(f"🔄 {self.config.name} ({masked}) hết quota")

    def call(
        self,
        prompt: str,
        system_prompt: str,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        """
        Make an API call and return the response text.

        Returns:
            Response text, or None if quota exhausted (caller should try next provider)

        Raises:
            Exception for non-retryable errors
        """
        base_delays = [3, 8, 15]
        last_error: Optional[Exception] = None

        for attempt in range(self.config.max_retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.config.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.7,
                )
                text = response.choices[0].message.content
                return text.strip() if text else ""

            except Exception as e:
                last_error = e
                error_str = str(e)

                is_quota = (
                    "429" in error_str
                    or "rate_limit" in error_str.lower()
                    or "quota" in error_str.lower()
                    or "RESOURCE_EXHAUSTED" in error_str
                )
                is_server = (
                    "503" in error_str
                    or "502" in error_str
                    or "500" in error_str
                    or "UNAVAILABLE" in error_str
                )

                if is_quota:
                    self.mark_exhausted()
                    return None  # Signal to try next provider

                if is_server and attempt < self.config.max_retries:
                    delay = base_delays[min(attempt, len(base_delays) - 1)]
                    msg = (
                        f"⚠️ {self.config.name} server lỗi tạm, "
                        f"thử lại sau {delay}s... (lần {attempt + 1}/{self.config.max_retries})"
                    )
                    print(msg)
                    if progress_callback:
                        progress_callback(msg)
                    time.sleep(delay)
                    continue

                if attempt == self.config.max_retries and is_server:
                    self.mark_exhausted()
                    return None

                # Non-retryable error — propagate
                raise last_error

        if last_error is not None:
            raise last_error
        raise RuntimeError(f"{self.config.name}: all retries exhausted with no response")


class ProviderRouter:
    """
    Routes translation requests across multiple LLM providers.

    Automatically rotates through providers when one hits quota limits.
    Falls back to Google Translate as last resort.
    """

    def __init__(self, fallback_to_google: bool = True):
        self.providers: List[LLMProvider] = []
        self.fallback_to_google = fallback_to_google
        self._current_provider_index = 0

    def add_provider(self, config: ProviderConfig, api_key: str):
        """Add a provider with the given API key."""
        self.providers.append(LLMProvider(config, api_key))

    @property
    def has_providers(self) -> bool:
        """Check if any providers are configured."""
        return len(self.providers) > 0

    @property
    def rate_limit_delay(self) -> float:
        """Get the rate limit delay for the current provider."""
        if self.providers:
            idx = min(self._current_provider_index, len(self.providers) - 1)
            return self.providers[idx].config.rate_limit_delay
        return 2.0

    def _get_available_provider(self) -> Optional[LLMProvider]:
        """Find the next available (non-exhausted) provider."""
        for i in range(len(self.providers)):
            idx = (self._current_provider_index + i) % len(self.providers)
            if self.providers[idx].is_available:
                self._current_provider_index = idx
                return self.providers[idx]
        return None

    def call(
        self,
        prompt: str,
        system_prompt: str,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Optional[str]:
        """
        Route a call through available providers.

        Returns:
            Response text, or None if all providers exhausted
            (and fallback_to_google is True — caller should use Google Translate)
        """
        while True:
            provider = self._get_available_provider()
            if provider is None:
                if self.fallback_to_google:
                    total = len(self.providers)
                    names = ", ".join(p.config.name for p in self.providers)
                    msg = (
                        f"⚠️ Tất cả {total} provider ({names}) đã hết quota. "
                        f"Tự động dùng Google Translate."
                    )
                    print(msg)
                    if progress_callback:
                        progress_callback(msg)
                    return None
                else:
                    # Wait for earliest cooldown
                    exhausted_times = [
                        p.exhausted_at for p in self.providers
                        if p.exhausted_at is not None
                    ]
                    if exhausted_times:
                        earliest = min(exhausted_times)
                        wait = 65 - (time.time() - earliest) + 2
                        if wait > 0:
                            msg = f"⏳ Tất cả provider hết quota. Chờ {wait:.0f}s..."
                            print(msg)
                            if progress_callback:
                                progress_callback(msg)
                            time.sleep(wait)
                        # Reset all providers
                        for p in self.providers:
                            p.exhausted_at = None
                            p._client = None
                        continue
                    return None

            msg = f"🌐 Dùng {provider.config.name} ({provider.config.model})"
            print(msg)
            if progress_callback:
                progress_callback(msg)

            result = provider.call(prompt, system_prompt, progress_callback)

            if result is not None:
                return result

            # Provider exhausted, try next
            msg = f"🔄 {provider.config.name} hết quota, thử provider tiếp..."
            print(msg)
            if progress_callback:
                progress_callback(msg)
            # Move to next provider
            self._current_provider_index = (
                self._current_provider_index + 1
            ) % len(self.providers)


class OllamaProvider(LLMProvider):
    """
    Ollama provider — runs locally, no API key needed.

    Uses OpenAI-compatible API at localhost:11434/v1.
    Supports custom base_url and model via environment variables:
      - OLLAMA_BASE_URL (default: http://localhost:11434/v1)
      - OLLAMA_MODEL (default: qwen2.5:7b)
    """

    def __init__(self, config: Optional[ProviderConfig] = None):
        # Allow overriding base_url and model from env
        if config is None:
            config = ProviderConfig(
                name="Ollama (Local)",
                base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
                model=os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
                env_key="",
                rate_limit_delay=0.0,
                max_retries=2,
                priority=0,
            )
        super().__init__(config, api_key="ollama")  # Dummy key

    @property
    def client(self):
        """Lazy-load OpenAI client for Ollama (no real API key needed)."""
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                api_key="ollama",  # Ollama ignores API key
                base_url=self.config.base_url,
            )
        return self._client

    @staticmethod
    def is_ollama_running(base_url: str = None) -> bool:
        """
        Check if Ollama server is running by pinging its API endpoint.

        Args:
            base_url: Ollama base URL (default from env or localhost:11434)

        Returns:
            True if Ollama is reachable
        """
        if base_url is None:
            base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        # Strip /v1 suffix for the health check
        health_url = base_url.replace("/v1", "")
        try:
            import urllib.request
            req = urllib.request.Request(health_url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    def list_models(self) -> List[str]:
        """
        List available models on the Ollama server.

        Returns:
            List of model names
        """
        try:
            models = self.client.models.list()
            return [m.id for m in models.data]
        except Exception:
            return []


def build_provider_router(
    extra_keys: Optional[Dict[str, str]] = None,
    fallback_to_google: bool = True,
) -> ProviderRouter:
    """
    Auto-detect available API keys from environment and build a ProviderRouter.

    Checks for each provider's env var. Any provider with a valid key
    is added to the router in priority order.

    Args:
        extra_keys: Optional dict of {provider_name: api_key} to add manually
        fallback_to_google: Fall back to Google Translate when all exhausted

    Returns:
        Configured ProviderRouter (may have 0 providers if no keys found)
    """
    router = ProviderRouter(fallback_to_google=fallback_to_google)
    extra = extra_keys or {}

    # Sort providers by priority
    sorted_providers = sorted(PROVIDERS.items(), key=lambda x: x[1].priority)

    for name, config in sorted_providers:
        # Check explicit keys first, then env vars
        key = extra.get(name) or os.environ.get(config.env_key, "")
        if key:
            router.add_provider(config, key)
            masked = key[:8] + "..."
            print(f"✅ {config.name} ({config.model}) — key: {masked}")

    # Auto-detect Ollama if running locally
    if OllamaProvider.is_ollama_running():
        ollama = OllamaProvider()
        router.add_provider(ollama.config, "ollama")
        print(f"✅ {ollama.config.name} ({ollama.config.model}) — local")

    if not router.has_providers:
        print("⚠️ Không tìm thấy API key cho bất kỳ LLM provider nào")

    return router


def build_ollama_router(
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    fallback_to_google: bool = True,
) -> ProviderRouter:
    """
    Build a ProviderRouter with only Ollama as provider.

    Args:
        base_url: Ollama API base URL (default: http://localhost:11434/v1)
        model: Ollama model name (default: qwen2.5:7b)
        fallback_to_google: Fall back to Google Translate if Ollama fails

    Returns:
        Configured ProviderRouter with Ollama
    """
    config = ProviderConfig(
        name="Ollama (Local)",
        base_url=base_url or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
        model=model or os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"),
        env_key="",
        rate_limit_delay=0.0,
        max_retries=2,
        priority=0,
    )
    router = ProviderRouter(fallback_to_google=fallback_to_google)
    router.add_provider(config, "ollama")
    print(f"✅ {config.name} ({config.model}) — {config.base_url}")
    return router
