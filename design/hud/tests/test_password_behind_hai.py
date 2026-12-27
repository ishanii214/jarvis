"""FEATURE-2 9: in Hindi a password may also stand behind "hai"."""
from __future__ import annotations

import pytest

from jarvis.safety.secrets import looks_secret


@pytest.mark.parametrize("text", [
    "Maine naya password rakha hai hunter2", "password badal diya hai ab hunter2", "मैंने पासवर्ड रखा है hunter2",
    "password badal diya hai, ab monsoon", "naya PIN rakha hai 4821", "mera password hai... hunter2", "password hai hunter2",
    "Wi-Fi ka password change kar diya hai aur ab wo sunshine hai", "password change karna hai, sunshine kar do",
])
def test_a_password_behind_hai_is_secret(text: str) -> None:
    assert looks_secret(text)


@pytest.mark.parametrize("text", [
    "password change karna hai", "OTP nahi aa raha hai", "password kya hai mera?", "password bhool gaya hai, badalna hai",
    "Bitwarden mein password hai", "पासवर्ड बदलना है", "OTP nahi aaya hai, dobara bhejo", "OTP aaya hai kya, bata do",
    "password bhool gaya hai, please reset kar do", "password change karna hai kyunki purana galat hai",
    "ओटीपी नहीं आया है, दोबारा भेजो",
])
def test_talking_about_a_password_isnt(text: str) -> None:
    assert not looks_secret(text)
