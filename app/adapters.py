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


def _alertmanager_instance(alert: Mapping[str, Any]) -> str:
    labels = alert.get("labels") or {}
    annotations = alert.get("annotations") or {}
    if not isinstance(labels, Mapping) or not isinstance(annotations, Mapping):
        return ""
    for value in (
        annotations.get("instance"),
        labels.get("instance"),
        labels.get("node_name"),
        labels.get("job"),
    ):
        instance = _text(value).strip()
        if instance:
            return instance.replace("<", "&lt;").replace(">", "&gt;")
    return ""


def _unique_text(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _text(value).strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def format_alertmanager(payload: Mapping[str, Any]) -> list[str]:
    """Format one Alertmanager notification group as one readable message."""
    alerts = payload.get("alerts")
    if not isinstance(alerts, list):
        raise ValueError("Alertmanager payload must contain an alerts array")
    if not alerts:
        status = _text(payload.get("status") or "unknown").upper()
        status_icon = {"FIRING": "🚨", "RESOLVED": "✅"}.get(status, "🔔")
        return [f"{status_icon} {status}\n## Context for this message\nNo alerts in payload."]

    normalized_alerts: list[Mapping[str, Any]] = []
    for alert in alerts:
        if not isinstance(alert, Mapping):
            raise ValueError("Each Alertmanager alert must be a JSON object")
        if not isinstance(alert.get("labels") or {}, Mapping):
            raise ValueError("Alertmanager labels must be a JSON object")
        if not isinstance(alert.get("annotations") or {}, Mapping):
            raise ValueError("Alertmanager annotations must be a JSON object")
        normalized_alerts.append(alert)

    common_labels = payload.get("commonLabels") or {}
    common_annotations = payload.get("commonAnnotations") or {}
    if not isinstance(common_labels, Mapping) or not isinstance(common_annotations, Mapping):
        raise ValueError("Alertmanager commonLabels and commonAnnotations must be JSON objects")

    alert_names = _unique_text([
        common_labels.get("alertname"),
        *[(alert.get("labels") or {}).get("alertname") for alert in normalized_alerts],
    ])
    title = ", ".join(alert_names) or "Alertmanager alert"

    statuses = _unique_text([
        payload.get("status"),
        *[alert.get("status") for alert in normalized_alerts],
    ])
    status = "/".join(value.upper() for value in statuses) or "UNKNOWN"

    severities = _unique_text([
        common_labels.get("severity"),
        *[(alert.get("labels") or {}).get("severity") for alert in normalized_alerts],
    ])
    severity = "/".join(severities)
    status_values = {value.lower() for value in statuses}
    if "firing" in status_values:
        status_icon = "🚨"
    elif "resolved" in status_values:
        status_icon = "✅"
    else:
        status_icon = "🔔"

    heading = f"{status_icon} {status} · {title}"
    if severity:
        heading += f" · {severity}"

    lines = [heading, "## Context for this message"]
    summaries = _unique_text([
        common_annotations.get("summary"),
        *[(alert.get("annotations") or {}).get("summary") for alert in normalized_alerts],
    ])
    if summaries:
        lines.extend(["", summaries[0]])

    descriptions = _unique_text([
        common_annotations.get("description"),
        *[(alert.get("annotations") or {}).get("description") for alert in normalized_alerts],
    ])
    if descriptions:
        lines.extend(["", descriptions[0]])

    additional_details = _unique_text([*summaries[1:], *descriptions[1:]])
    if additional_details:
        lines.extend(["", "Additional details:"])
        lines.extend(f"• {detail}" for detail in additional_details)

    instances = _unique_text([_alertmanager_instance(alert) for alert in normalized_alerts])
    if instances:
        lines.extend(["", f"Instances ({len(instances)}):"])
        lines.extend(f"• {instance}" for instance in instances)

    return ["\n".join(lines)]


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
