from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeSender:
    def __init__(self, error=None):
        self.sent = []
        self.error = error

    def send_text(self, channel_id, text):
        if self.error:
            raise self.error
        self.sent.append((channel_id, text))


def settings(**overrides):
    values = {
        "vk_workspace_bot_token": "bot-token",
        "alertmanager_allowed_channel_ids": "channel-alertmanager,channel-alertmanager-info,channel-alertmanager-dev",
        "nxs_backup_channel_id": "channel-backup",
        "zabbix_channel_id": "channel-zabbix",
        "alertmanager_webhook_secret": "am-secret",
        "nxs_backup_webhook_secret": "nxs-secret",
        "zabbix_webhook_secret": "zbx-secret",
    }
    values.update(overrides)
    return Settings(**values)


def test_each_route_sends_to_its_own_channel():
    sender = FakeSender()
    app = create_app(settings(), sender)
    headers_by_route = {
        "/webhooks/alertmanager": {
            "X-Webhook-Token": "am-secret",
            "X-VK-Workspace-Channel-ID": "channel-alertmanager",
        },
        "/webhooks/nxs-backup": {"X-Webhook-Token": "nxs-secret"},
        "/webhooks/zabbix": {"X-Webhook-Token": "zbx-secret"},
    }
    payload_by_route = {
        "/webhooks/alertmanager": {"status": "firing", "alerts": [{"labels": {"alertname": "Test"}}]},
        "/webhooks/nxs-backup": {"message": "Backup finished"},
        "/webhooks/zabbix": {"subject": "Problem", "message": "Disk full"},
    }
    with TestClient(app) as client:
        for route, headers in headers_by_route.items():
            response = client.post(route, headers=headers, json=payload_by_route[route])
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "accepted"
    assert [channel for channel, _ in sender.sent] == [
        "channel-alertmanager", "channel-backup", "channel-zabbix"
    ]


def test_alertmanager_channel_header_selects_destination():
    sender = FakeSender()
    app = create_app(settings(), sender)
    with TestClient(app) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={
                "X-Webhook-Token": "am-secret",
                "X-VK-Workspace-Channel-ID": "channel-alertmanager-info",
            },
            json={"status": "firing", "alerts": [{"labels": {"alertname": "Test"}}]},
        )
    assert response.status_code == 200
    assert sender.sent[0][0] == "channel-alertmanager-info"


def test_alertmanager_requires_allowed_channel_header():
    with TestClient(create_app(settings(), FakeSender())) as client:
        missing = client.post(
            "/webhooks/alertmanager",
            headers={"X-Webhook-Token": "am-secret"},
            json={"alerts": []},
        )
        unknown = client.post(
            "/webhooks/alertmanager",
            headers={
                "X-Webhook-Token": "am-secret",
                "X-VK-Workspace-Channel-ID": "not-allowed",
            },
            json={"alerts": []},
        )
    assert missing.status_code == 400
    assert unknown.status_code == 403


def test_alertmanager_accepts_standard_bearer_auth_header():
    sender = FakeSender()
    with TestClient(create_app(settings(), sender)) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={
                "Authorization": "Bearer am-secret",
                "X-VK-Workspace-Channel-ID": "channel-alertmanager",
            },
            json={"status": "firing", "alerts": [{"labels": {"alertname": "Test"}}]},
        )
    assert response.status_code == 200
    assert sender.sent[0][0] == "channel-alertmanager"


def test_wrong_secret_rejected_before_payload_processing():
    sender = FakeSender()
    with TestClient(create_app(settings(), sender)) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={
                "X-Webhook-Token": "wrong",
                "X-VK-Workspace-Channel-ID": "channel-alertmanager",
            },
            content="not json",
        )
    assert response.status_code == 401
    assert sender.sent == []


def test_missing_secret_configuration_returns_service_unavailable():
    with TestClient(create_app(settings(alertmanager_webhook_secret=""), FakeSender())) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={"X-VK-Workspace-Channel-ID": "channel-alertmanager"},
            json={"alerts": []},
        )
    assert response.status_code == 503


def test_malformed_payload_returns_client_error():
    with TestClient(create_app(settings(), FakeSender())) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={
                "X-Webhook-Token": "am-secret",
                "X-VK-Workspace-Channel-ID": "channel-alertmanager",
                "Content-Type": "application/json",
            },
            content="{invalid",
        )
    assert response.status_code == 400


def test_oversized_payload_is_rejected():
    configured = settings(max_request_bytes=8)
    with TestClient(create_app(configured, FakeSender())) as client:
        response = client.post(
            "/webhooks/alertmanager",
            headers={
                "X-Webhook-Token": "am-secret",
                "X-VK-Workspace-Channel-ID": "channel-alertmanager",
            },
            json={"alerts": []},
        )
    assert response.status_code == 413


def test_missing_required_nxs_message_is_unprocessable():
    with TestClient(create_app(settings(), FakeSender())) as client:
        response = client.post("/webhooks/nxs-backup", headers={"X-Webhook-Token": "nxs-secret"}, json={"level": "error"})
    assert response.status_code == 422


def test_vk_failure_returns_502_for_source_retry():
    with TestClient(create_app(settings(), FakeSender(RuntimeError("network error")))) as client:
        response = client.post(
            "/webhooks/zabbix", headers={"X-Webhook-Token": "zbx-secret"}, json={"message": "Alert"}
        )
    assert response.status_code == 502
    assert response.json()["detail"] == "Failed to deliver notification to VK Workspace"


def test_live_and_ready_probes():
    with TestClient(create_app(settings(), FakeSender())) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200
    unconfigured = settings(vk_workspace_bot_token="")
    with TestClient(create_app(unconfigured, None)) as client:
        assert client.get("/health/ready").status_code == 503
