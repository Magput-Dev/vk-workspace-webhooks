import pytest

from app.adapters import format_alertmanager, format_nxs_backup, format_zabbix


def test_alertmanager_formats_each_alert_and_state():
    messages = format_alertmanager({
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {"alertname": "HighCPU", "instance": "node-1"},
                "annotations": {"summary": "CPU is high"},
                "startsAt": "2026-01-01T00:00:00Z",
            },
            {"status": "resolved", "labels": {"alertname": "DiskFull"}},
        ],
    })
    assert len(messages) == 2
    assert "[FIRING] HighCPU" in messages[0]
    assert "instance: node-1" in messages[0]
    assert "summary: CPU is high" in messages[0]
    assert "[RESOLVED] DiskFull" in messages[1]


def test_alertmanager_empty_group_is_not_dropped():
    assert format_alertmanager({"status": "resolved", "alerts": []}) == [
        "Alertmanager notification (resolved): no alerts in payload"
    ]


def test_alertmanager_rejects_invalid_alert_shape():
    with pytest.raises(ValueError):
        format_alertmanager({"alerts": ["not an object"]})


def test_nxs_uses_configured_nested_message_key_and_preserves_extras():
    messages = format_nxs_backup({"event": {"text": "Backup failed"}, "level": "error"}, "event.text")
    assert "[NXS Backup] Backup failed" in messages[0]
    assert '"level": "error"' in messages[0]


def test_nxs_requires_message():
    with pytest.raises(ValueError, match="missing configured message key"):
        format_nxs_backup({"level": "info"}, "message")


def test_zabbix_formats_subject_and_message():
    assert format_zabbix({"subject": "Problem", "message": "Host unavailable"}, "message", "subject") == [
        "[Zabbix] Problem\nHost unavailable"
    ]


def test_zabbix_falls_back_to_raw_json_for_custom_payload():
    formatted = format_zabbix({"trigger": "problem", "host": "srv-1"}, "message", "subject")[0]
    assert "[Zabbix]" in formatted
    assert '"trigger": "problem"' in formatted
    assert '"host": "srv-1"' in formatted
