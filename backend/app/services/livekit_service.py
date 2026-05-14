from __future__ import annotations

from ..config import Settings
from ..models.schemas import LiveKitTokenRequest, LiveKitTokenResponse


def _normalize_livekit_ws_url(url: str) -> str:
    normalized = url.strip().rstrip("/")
    if normalized.startswith("http://"):
        return f"ws://{normalized[len('http://'):]}"
    if normalized.startswith("https://"):
        return f"wss://{normalized[len('https://'):]}"
    return normalized


class LiveKitService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def create_token(self, request: LiveKitTokenRequest) -> LiveKitTokenResponse:
        if not self.settings.livekit_is_configured:
            raise ValueError("LiveKit is not configured. Set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET.")

        try:
            from livekit import api
        except ImportError as exc:
            raise ValueError("livekit-api is not installed. Install backend requirements first.") from exc

        grants = api.VideoGrants(
            room_join=True,
            room=request.room_name,
            can_publish=True,
            can_subscribe=True,
            can_publish_data=True,
        )
        token = (
            api.AccessToken(self.settings.livekit_api_key, self.settings.livekit_api_secret)
            .with_identity(request.identity)
            .with_name(request.display_name or request.identity)
            .with_grants(grants)
            .to_jwt()
        )
        return LiveKitTokenResponse(
            token=token,
            url=_normalize_livekit_ws_url(self.settings.livekit_url),
            room_name=request.room_name,
            identity=request.identity,
        )
