import json
from collections.abc import Mapping
from typing import Any

from app.config import Settings


def _field(data: Mapping[str, Any], path: str) -> Any:
    """Read a dotted path from a JSON object; return None when it is absent."""
    value: Any = data
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return None
        value = value[part]
    return value


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return str(value)


def format_alertmanager(payload: Mapping[str, Any]) -> list[str]:
    alerts = payload.get("alerts")
    if not isinstance(alerts, list):
        raise ValueError("Alertmanager payload must contain an alerts array")
    if not alerts:
        status = _text(payload.get("status")) or "unknown"
        return [f"Alertmanager notification ({status}): no alerts in payload"]

    messages: list[str] = []
    for alert in alerts:
        if not isinstance(alert, Mapping):
            raise ValueError("Each Alertmanager alert must be a JSON object")
        labels = alert.get("labels") or {}
        annotations = alert.get("annotations") or {}
        if not isinstance(labels, Mapping) or not isinstance(annotations, Mapping):
            raise ValueError("Alertmanager labels and annotations must be JSON objects")

        status = _text(alert.get("status") or payload.get("status") or "unknown").upper()
        name = _text(labels.get("alertname") or "Alert")
        lines = [f"[{status}] {name}"]
        for key, value in sorted(labels.items()):
            if key != "alertname":
                lines.append(f"{key}: {_text(value)}")
        for key, value in sorted(annotations.items()):
            lines.append(f"{key}: {_text(value)}")
        for key, title in (("startsAt", "Started"), ("endsAt", "Ended"),
                           ("generatorURL", "Source")):
            value = alert.get(key)
            if value:
                lines.append(f"{title}: {_text(value)}")
        messages.append("\n".join(lines))
    return messages


def format_nxs_backup(payload: Mapping[str, Any], message_key: str) -> list[str]:
    message = _text(_field(payload, message_key))
    if not message.strip():
        raise ValueError(f"NXS Backup payload is missing configured message key '{message_key}'")
    lines = [f"[NXS Backup] {message.strip()}"]
    extras = {key: value for key, value in payload.items() if key != message_key}
    if extras:
        lines.append("Details: " + _text(extras))
    return ["\n".join(lines)]


def format_zabbix(payload: Mapping[str, Any], message_field: str, subject_field: str) -> list[str]:
    subject = _text(_field(payload, subject_field)).strip()
    message = _text(_field(payload, message_field)).strip()
    if not subject and not message:
        # Zabbix media-type webhook fields are user-defined; preserve unknown JSON rather than dropping it.
        message = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, default=str)
    if subject and message:
        text = f"[Zabbix] {subject}\n{message}"
    else:
        text = f"[Zabbix] {subject or message}"
    return [text]
