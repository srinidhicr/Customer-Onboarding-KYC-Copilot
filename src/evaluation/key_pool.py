"""Deterministic Gemini API Key Pool with Quota-Awareness and Rotation.

Implements:
  1. Discovery of 1..N Gemini API keys from GEMINI_API_KEY_1..N or default GEMINI_API_KEY.
  2. Deterministic round-robin selection (selected_slot = request_index % N).
  3. Quota-exhaustion detection (429, RESOURCE_EXHAUSTED, free tier limit).
  4. Safe telemetry without ever exposing secret API key strings.
"""

import logging
import os
import re
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Patterns identifying Gemini quota / rate-limit exhaustion
QUOTA_ERROR_PATTERNS = [
    r"429",
    r"RESOURCE_EXHAUSTED",
    r"generate_content_free_tier_requests",
    r"quota exceeded",
    r"rate limit",
    r"ResourceExhausted",
    r"exceeded your current quota",
]
_QUOTA_REGEX = re.compile("|".join(QUOTA_ERROR_PATTERNS), re.IGNORECASE)


class QuotaExhaustedError(Exception):
    """Raised when all configured Gemini API keys are quota-exhausted."""
    pass


class GeminiKeyPool:
    """Thread-safe deterministic round-robin API key pool for Gemini LLM evaluation."""

    def __init__(self, keys: Optional[List[str]] = None):
        """Initialize the key pool.

        Args:
            keys: Optional explicit list of API keys. If None, auto-discovered from environment.
        """
        self._lock = threading.Lock()
        self._request_counter: int = 0
        self._requests_by_slot: Dict[int, int] = {}
        self._exhausted_slots: Set[int] = set()
        self._exhaustion_reasons: Dict[int, str] = {}

        if keys is not None:
            raw_keys = keys
        else:
            raw_keys = self._discover_env_keys()

        # Filter out empty or placeholder keys
        valid_keys = [
            k.strip() for k in raw_keys
            if isinstance(k, str) and k.strip() and not k.strip().startswith("your_gemini_api_key")
        ]

        if not valid_keys:
            # Fallback to default GEMINI_API_KEY
            fallback = os.getenv("GEMINI_API_KEY", "").strip()
            if fallback and not fallback.startswith("your_gemini_api_key"):
                valid_keys = [fallback]

        # Key slots are 1-indexed: {1: key1, 2: key2, ...}
        self._slots: Dict[int, str] = {i + 1: k for i, k in enumerate(valid_keys)}
        for slot in self._slots:
            self._requests_by_slot[slot] = 0

    @staticmethod
    def _discover_env_keys() -> List[str]:
        """Discover GEMINI_API_KEY_1, GEMINI_API_KEY_2, etc., in numbered order."""
        discovered: List[Tuple[int, str]] = []
        pattern = re.compile(r"^GEMINI_API_KEY_(\d+)$")

        for k, v in os.environ.items():
            match = pattern.match(k.strip())
            if match and v.strip():
                idx = int(match.group(1))
                discovered.append((idx, v.strip()))

        # Sort strictly by index number
        discovered.sort(key=lambda x: x[0])
        return [item[1] for item in discovered]

    @property
    def total_configured(self) -> int:
        """Total number of configured keys in pool."""
        return len(self._slots)

    def has_available_keys(self) -> bool:
        """Check if any unexhausted key slot remains available."""
        with self._lock:
            if not self._slots:
                return False
            return len(self._exhausted_slots) < len(self._slots)

    def get_next_key(self) -> Tuple[int, str]:
        """Select the next eligible key using deterministic round-robin.

        Returns:
            Tuple of (slot_number, api_key).

        Raises:
            QuotaExhaustedError: If all configured keys are quota-exhausted or no keys configured.
        """
        with self._lock:
            if not self._slots:
                raise QuotaExhaustedError("No Gemini API keys configured in pool.")

            num_keys = len(self._slots)
            available = [s for s in self._slots if s not in self._exhausted_slots]

            if not available:
                raise QuotaExhaustedError(
                    f"All {num_keys} configured Gemini API key slots are quota-exhausted."
                )

            # Normal deterministic round-robin slot calculation
            target_slot = (self._request_counter % num_keys) + 1
            self._request_counter += 1

            # If target slot is exhausted, pick the next available slot in order
            if target_slot in self._exhausted_slots:
                # Find next slot >= target_slot or wrap around
                subsequent = [s for s in available if s >= target_slot]
                if subsequent:
                    chosen_slot = min(subsequent)
                else:
                    chosen_slot = min(available)
            else:
                chosen_slot = target_slot

            self._requests_by_slot[chosen_slot] = self._requests_by_slot.get(chosen_slot, 0) + 1
            return chosen_slot, self._slots[chosen_slot]

    def mark_quota_exhausted(self, slot_number: int, reason: str = "") -> None:
        """Mark a specific key slot as temporarily exhausted due to rate limits."""
        with self._lock:
            if slot_number in self._slots:
                self._exhausted_slots.add(slot_number)
                self._exhaustion_reasons[slot_number] = reason or "429 Quota Exhausted"
                logger.warning(
                    f"Gemini API key slot {slot_number} marked quota-exhausted: {reason}"
                )

    def reset_exhaustion_state(self) -> None:
        """Reset temporary quota-exhaustion flags across all slots."""
        with self._lock:
            self._exhausted_slots.clear()
            self._exhaustion_reasons.clear()

    def get_status(self) -> Dict[str, Any]:
        """Return safe telemetry metadata without exposing secret credentials."""
        with self._lock:
            available = [s for s in self._slots if s not in self._exhausted_slots]
            return {
                "configured_slots": len(self._slots),
                "requests_by_slot": dict(self._requests_by_slot),
                "quota_exhausted_slots": sorted(list(self._exhausted_slots)),
                "available_slots": sorted(available),
                "is_fully_exhausted": len(available) == 0,
            }

    @staticmethod
    def is_quota_error(error: Exception) -> bool:
        """Inspect exception to determine if it represents a Gemini quota/rate-limit error."""
        err_str = str(error)
        err_type = type(error).__name__

        if _QUOTA_REGEX.search(err_str) or _QUOTA_REGEX.search(err_type):
            return True

        # Check response status if available on HTTP exception objects
        if hasattr(error, "status_code") and getattr(error, "status_code") == 429:
            return True
        if hasattr(error, "code") and getattr(error, "code") == 429:
            return True

        return False


# Global default key pool instance
_DEFAULT_KEY_POOL: Optional[GeminiKeyPool] = None
_POOL_LOCK = threading.Lock()


def get_key_pool() -> GeminiKeyPool:
    """Retrieve or initialize the singleton GeminiKeyPool instance."""
    global _DEFAULT_KEY_POOL
    with _POOL_LOCK:
        if _DEFAULT_KEY_POOL is None:
            _DEFAULT_KEY_POOL = GeminiKeyPool()
        return _DEFAULT_KEY_POOL


def reset_key_pool(keys: Optional[List[str]] = None) -> GeminiKeyPool:
    """Reset the global singleton key pool with optional new keys."""
    global _DEFAULT_KEY_POOL
    with _POOL_LOCK:
        _DEFAULT_KEY_POOL = GeminiKeyPool(keys=keys)
        return _DEFAULT_KEY_POOL
