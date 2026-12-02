import asyncio
import json
import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request, status

from app.adapters import format_alertmanager, format_nxs_backup, format_zabbix
from app.config import Settings, get_settings
from app.security import require_webhook_secret
from app.vk_sender import VKWorkspaceSender

logger = logging.getLogger("alert_webhooks")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    if app.state.sender is None and settings.vk_workspace_bot_token:
        app.state.sender = VKWorkspaceSender(settings.vk_workspace_bot_token, settings.vk_workspace_api_url)
    try:
        yield
    finally:
        close = getattr(app.state.sender, "close", None)
        if callable(close):
            await asyncio.to_thread(close)


def create_app(settings: Settings | None = None, sender: Any | None = None) -> FastAPI:
    app = FastAPI(
        title="VK Workspace Alert Webhooks",
        version="0.2.1",
        description="Receive monitoring webhooks and forward alerts to dedicated VK Workspace channels.",
        lifespan=lifespan,
    )
    app.state.settings = settings or get_settings()
    app.state.sender = sender

    @app.get("/health/live", tags=["health"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def readiness() -> dict[str, str]:
        configured = bool(
            app.state.settings.vk_workspace_bot_token
            and app.state.sender is not None
            and app.state.settings.alertmanager_allowed_channel_ids
            and app.state.settings.nxs_backup_channel_id
            and app.state.settings.zabbix_channel_id
            and app.state.settings.alertmanager_webhook_secret
            and app.state.settings.nxs_backup_webhook_secret
            and app.state.settings.zabbix_webhook_secret
        )
        if not configured:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Service is not fully configured")
        return {"status": "ready"}

    async def read_json_object(request: Request) -> Mapping[str, Any]:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > app.state.settings.max_request_bytes:
                    raise HTTPException(status_code=413, detail="Request body is too large")
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid Content-Length") from None
        body = await request.body()
        if len(body) > app.state.settings.max_request_bytes:
            raise HTTPException(status_code=413, detail="Request body is too large")
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise HTTPException(status_code=400, detail="Request body must be valid JSON") from None
        if not isinstance(payload, Mapping):
            raise HTTPException(status_code=400, detail="Request body must be a JSON object")
        return payload

    async def deliver(
        request: Request,
        *,
        secret: str,
        channel_id: str,
        formatter: Callable[[Mapping[str, Any]], list[str]],
    ) -> dict[str, Any]:
        await require_webhook_secret(request, secret)
        if not channel_id:
            raise HTTPException(status_code=503, detail="Destination channel is not configured")
        payload = await read_json_object(request)
        try:
            messages = formatter(payload)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        if app.state.sender is None:
            raise HTTPException(status_code=503, detail="VK Workspace sender is not configured")
        try:
            for message in messages:
                message = message.strip()
                if not message:
                    continue
                limit = app.state.settings.max_message_chars
                if len(message) > limit:
                    message = message[: max(0, limit - 20)].rstrip() + "\n… (truncated)"
                await asyncio.to_thread(app.state.sender.send_text, channel_id, message)
        except Exception as error:
            # SDK network errors may include a URL containing the bot token; do not log exception text.
            logger.error("Failed to deliver a webhook notification (%s)", type(error).__name__)
            raise HTTPException(status_code=502, detail="Failed to deliver notification to VK Workspace") from None
        return {"status": "accepted", "messages_sent": len(messages)}

    @app.post("/webhooks/alertmanager", tags=["webhooks"])
    async def alertmanager(request: Request) -> dict[str, Any]:
        settings = app.state.settings
        await require_webhook_secret(request, settings.alertmanager_webhook_secret)
        allowed_channel_ids = {
            channel_id.strip()
            for channel_id in settings.alertmanager_allowed_channel_ids.split(",")
            if channel_id.strip()
        }
        requested_channel_id = request.headers.get("X-VK-Workspace-Channel-ID", "").strip()
        if not requested_channel_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="X-VK-Workspace-Channel-ID header is required",
            )
        if not allowed_channel_ids:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Alertmanager destination channels are not configured",
            )
        if requested_channel_id not in allowed_channel_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Requested VK Workspace channel is not allowed",
            )
        return await deliver(
            request,
            secret=settings.alertmanager_webhook_secret,
            channel_id=requested_channel_id,
            formatter=format_alertmanager,
        )

    @app.post("/webhooks/nxs-backup", tags=["webhooks"])
    async def nxs_backup(request: Request) -> dict[str, Any]:
        settings = app.state.settings
        return await deliver(
            request,
            secret=settings.nxs_backup_webhook_secret,
            channel_id=settings.nxs_backup_channel_id,
            formatter=lambda payload: format_nxs_backup(payload, settings.nxs_message_key),
        )

    @app.post("/webhooks/zabbix", tags=["webhooks"])
    async def zabbix(request: Request) -> dict[str, Any]:
        settings = app.state.settings
        return await deliver(
            request,
            secret=settings.zabbix_webhook_secret,
            channel_id=settings.zabbix_channel_id,
            formatter=lambda payload: format_zabbix(
                payload, settings.zabbix_message_field, settings.zabbix_subject_field
            ),
        )

    return app


app = create_app()
