import pytest

from app.adapters import format_alertmanager, format_nxs_backup, format_zabbix


def test_alertmanager_formats_one_group_with_summary_description_and_unique_instances():
    messages = format_alertmanager({
        "status": "firing",
        "commonLabels": {"alertname": "KubeProxyDown", "severity": "critical"},
        "commonAnnotations": {
            "summary": "Target disappeared from discovery.",
            "description": "Kube-proxy target was not found.",
            "runbook_url": "https://example.invalid/runbook",
        },
        "alerts": [
            {
                "status": "firing",
                "labels": {"alertname": "KubeProxyDown", "severity": "critical", "instance": "node-1"},
                "annotations": {"summary": "Target disappeared from discovery."},
                "startsAt": "2026-01-01T00:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
                "generatorURL": "/graph?g0.expr=absent(up)",
            },
            {
                "status": "firing",
                "labels": {"alertname": "KubeProxyDown", "severity": "critical", "node_name": "node-2"},
                "annotations": {"description": "Kube-proxy target was not found."},
            },
            {
                "status": "firing",
                "labels": {"alertname": "KubeProxyDown", "severity": "critical", "job": "kube-proxy"},
                "annotations": {},
            },
            {
                "status": "firing",
                "labels": {"alertname": "KubeProxyDown", "severity": "critical", "instance": "node-1"},
                "annotations": {},
            },
        ],
    })
    assert len(messages) == 1
    message = messages[0]
    assert message.startswith(
        "🚨 FIRING · KubeProxyDown · critical\n## Context for this message"
    )
    assert "Target disappeared from discovery." in message
    assert "Kube-proxy target was not found." in message
    assert "Instances (3):" in message
    assert "• node-1" in message
    assert "• node-2" in message
    assert "• kube-proxy" in message
    assert message.count("Target disappeared from discovery.") == 1
    assert "runbook_url" not in message
    assert "Started" not in message
    assert "Ended" not in message
    assert "Source" not in message
    assert "/graph?" not in message


def test_alertmanager_status_emoji_is_independent_of_severity():
    message = format_alertmanager({
        "status": "resolved",
        "commonLabels": {"alertname": "Recovered", "severity": "warning"},
        "alerts": [
            {"status": "resolved", "labels": {"alertname": "Recovered", "severity": "warning"}},
        ],
    })[0]

    assert message.startswith(
        "✅ RESOLVED · Recovered · warning\n## Context for this message"
    )
    assert "🟠" not in message


def test_alertmanager_formats_different_alerts_in_the_same_group():
    message = format_alertmanager({
        "status": "firing",
        "alerts": [
            {"status": "firing", "labels": {"alertname": "One", "instance": "host-1"}, "annotations": {"summary": "first"}},
            {"status": "firing", "labels": {"alertname": "Two", "instance": "host-2"}, "annotations": {"summary": "second"}},
        ],
    })[0]
    assert message.startswith("🚨 FIRING · One, Two\n## Context for this message")
    assert "Instances (2):" in message
    assert "• host-1" in message
    assert "• host-2" in message
    assert "Additional details:" in message
    assert "first" in message
    assert "• second" in message


def test_alertmanager_falls_back_to_instance_labels_and_omits_missing_instances():
    message = format_alertmanager({
        "status": "firing",
        "alerts": [
            {"labels": {"job": "kube-proxy"}},
            {"labels": {"alertname": "NoInstance"}},
        ],
    })[0]
    assert "Instances (1):" in message
    assert "• kube-proxy" in message
    assert "None" not in message


def test_alertmanager_empty_group_is_not_dropped():
    assert format_alertmanager({"status": "resolved", "alerts": []}) == [
        "✅ RESOLVED\n## Context for this message\nNo alerts in payload."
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
