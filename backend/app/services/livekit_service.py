from __future__ import annotations

from ..config import Settings
from ..models.schemas import LiveKitTokenRequest, LiveKitTokenResponse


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
            url=self.settings.livekit_url,
            room_name=request.room_name,
            identity=request.identity,
        )
