from __future__ import annotations


class AvatarSignalService:
    """Phase 3/4 placeholder for viseme and blendshape generation."""

    def simple_mouth_signal(self, amplitude: float) -> dict[str, float]:
        normalized = max(0.0, min(1.0, amplitude))
        return {
            "mouth_open": normalized,
            "lip_round": normalized * 0.35,
            "eye_blink": 0.0,
        }
