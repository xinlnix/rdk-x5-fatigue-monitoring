import json
import time
from pathlib import Path


JSON_OK = "JSON_OK"
JSON_MISSING = "JSON_MISSING"
JSON_STALE = "JSON_STALE"
JSON_ERROR = "JSON_ERROR"


def clamp01(value, default=0.0):
    try:
        if value is None:
            return float(default)
        return max(0.0, min(float(value), 1.0))
    except (TypeError, ValueError):
        return float(default)


def payload_number(payload, keys, default=None):
    if not isinstance(payload, dict):
        return default
    for key in keys:
        if key not in payload:
            continue
        try:
            return float(payload[key])
        except (TypeError, ValueError):
            continue
    return default


def payload_bool(payload, keys, default=None):
    if not isinstance(payload, dict):
        return default
    for key in keys:
        if key not in payload:
            continue
        value = payload[key]
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ("1", "true", "yes", "y", "ok", "valid", "online", "registered", "fix"):
                return True
            if normalized in ("0", "false", "no", "n", "none", "offline", "invalid", "unregistered", "nofix"):
                return False
    return default


def payload_text(payload, keys, default=""):
    if not isinstance(payload, dict):
        return default
    for key in keys:
        value = payload.get(key)
        if value is not None and value != "":
            return str(value)
    return default


def read_live_json(path, stale_seconds, now=None, disabled_status="MODULE_DISABLED"):
    if not path:
        return {}, disabled_status, None
    now = time.time() if now is None else now
    json_path = Path(path)
    if not json_path.exists():
        return {}, JSON_MISSING, None
    try:
        mtime_age = max(0.0, now - json_path.stat().st_mtime)
        with json_path.open("r", encoding="utf-8-sig") as f:
            payload = json.load(f)
        if isinstance(payload, list):
            payload = payload[-1] if payload and isinstance(payload[-1], dict) else {}
        if not isinstance(payload, dict):
            return {}, JSON_ERROR, mtime_age
        payload_ts = payload_number(payload, ("timestamp", "ts", "epoch"), 0.0)
        age = mtime_age
        if payload_ts and payload_ts > 0 and payload_ts < now + 60:
            age = max(0.0, now - payload_ts)
        if stale_seconds > 0 and age > stale_seconds:
            return payload, JSON_STALE, age
        return payload, JSON_OK, age
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return {}, JSON_ERROR, None


def _valid_lat_lon(latitude, longitude):
    return (
        latitude is not None
        and longitude is not None
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
        and not (abs(latitude) < 1e-9 and abs(longitude) < 1e-9)
    )


def normalize_gps_payload(payload, status, age_seconds):
    latitude = payload_number(payload, ("latitude", "lat", "gps_latitude", "gps_lat"), None)
    longitude = payload_number(payload, ("longitude", "lng", "lon", "gps_longitude", "gps_lng", "gps_lon"), None)
    speed_kmh = payload_number(payload, ("speed_kmh", "speed", "vehicle_speed_kmh"), None)
    if speed_kmh is None:
        speed_mps = payload_number(payload, ("speed_mps", "mps"), None)
        if speed_mps is not None:
            speed_kmh = speed_mps * 3.6
    if speed_kmh is None:
        speed_knots = payload_number(payload, ("speed_knots", "knots"), None)
        if speed_knots is not None:
            speed_kmh = speed_knots * 1.852

    explicit_valid = payload_bool(payload, ("valid", "location_valid", "fix", "has_fix", "gps_fix"), None)
    fix_text = payload_text(payload, ("fix_type", "gps_status", "status"), "")
    has_location = _valid_lat_lon(latitude, longitude)
    location_valid = bool(has_location) if explicit_valid is None else bool(explicit_valid and has_location)
    location_valid = bool(location_valid and status == JSON_OK)
    if isinstance(fix_text, str) and fix_text.strip().lower() in ("nofix", "no_fix", "invalid"):
        location_valid = False

    if status == JSON_OK:
        normalized_status = "GPS_FIX" if location_valid else "GPS_NO_FIX"
    else:
        normalized_status = status

    return {
        "status": normalized_status,
        "raw_status": status,
        "age_seconds": None if age_seconds is None else round(float(age_seconds), 2),
        "valid": bool(location_valid),
        "latitude": None if latitude is None else round(float(latitude), 7),
        "longitude": None if longitude is None else round(float(longitude), 7),
        "speed_kmh": None if speed_kmh is None else round(max(0.0, float(speed_kmh)), 2),
        "course_deg": _rounded(payload_number(payload, ("course_deg", "course", "heading"), None), 2),
        "altitude_m": _rounded(payload_number(payload, ("altitude_m", "altitude"), None), 2),
        "satellites": _int_or_none(payload_number(payload, ("satellites", "satellite_count", "sats"), None)),
        "hdop": _rounded(payload_number(payload, ("hdop", "accuracy_hdop"), None), 2),
        "accuracy_m": _rounded(payload_number(payload, ("accuracy_m", "horizontal_accuracy"), None), 2),
        "gps_time": payload_text(payload, ("gps_time", "utc_time", "time"), ""),
        "source": payload_text(payload, ("source", "module", "device"), "gps"),
    }


def normalize_comm_payload(payload, status, age_seconds):
    csq = payload_number(payload, ("csq", "signal_csq"), None)
    signal_dbm = payload_number(payload, ("signal_dbm", "rssi_dbm", "rssi", "rsrp"), None)
    if signal_dbm is None and csq is not None and 0 <= csq <= 31:
        signal_dbm = -113.0 + 2.0 * csq
    registered = payload_bool(
        payload,
        ("registered", "network_registered", "attached", "lte_attached", "online"),
        None,
    )
    reg_text = payload_text(payload, ("registration", "cereg", "creg", "network_state", "status"), "")
    if registered is None and reg_text:
        registered = reg_text.strip().lower() in ("1", "5", "registered", "home", "roaming", "online", "attached")
    if registered is None:
        registered = status == JSON_OK

    weak_signal = False
    if csq is not None:
        weak_signal = csq < 10
    if signal_dbm is not None:
        weak_signal = signal_dbm < -103

    if status == JSON_OK and registered and not weak_signal:
        normalized_status = "COMM_OK"
    elif status == JSON_OK and registered and weak_signal:
        normalized_status = "COMM_WEAK_SIGNAL"
    elif status == JSON_OK:
        normalized_status = "COMM_NOT_REGISTERED"
    else:
        normalized_status = status

    return {
        "status": normalized_status,
        "raw_status": status,
        "age_seconds": None if age_seconds is None else round(float(age_seconds), 2),
        "module": payload_text(payload, ("module", "device", "modem"), "ADP-L610"),
        "operator": payload_text(payload, ("operator", "carrier", "plmn"), ""),
        "network_type": payload_text(payload, ("network_type", "rat", "access_tech"), "LTE Cat.1"),
        "apn": payload_text(payload, ("apn",), ""),
        "ip": payload_text(payload, ("ip", "local_ip", "pdp_ip"), ""),
        "sim_status": payload_text(payload, ("sim_status", "cpin", "sim"), ""),
        "registered": bool(registered),
        "csq": None if csq is None else int(csq),
        "signal_dbm": None if signal_dbm is None else round(float(signal_dbm), 1),
        "upload_ok": payload_bool(payload, ("upload_ok", "last_upload_ok", "mqtt_ok", "http_ok"), None),
        "last_upload_time": payload_text(payload, ("last_upload_time", "last_publish_time", "last_http_time"), ""),
        "mode": payload_text(payload, ("mode", "upload_mode", "protocol"), ""),
    }


def normalize_external_modules(module_entries):
    modules = []
    for entry in module_entries or []:
        payload = entry.get("payload", {})
        status = entry.get("status", "MODULE_DISABLED")
        path = entry.get("path", "")
        name = payload_text(payload, ("name", "module", "device", "type"), Path(path).stem if path else "module")
        module_status = payload_text(payload, ("module_status", "state", "status"), status)
        risk = payload_number(payload, ("risk", "risk_score", "fatigue_risk"), None)
        confidence = payload_number(payload, ("confidence", "quality", "sensor_confidence"), None)
        modules.append(
            {
                "name": name,
                "path": path,
                "status": status if status != JSON_OK else module_status,
                "age_seconds": None if entry.get("age") is None else round(float(entry.get("age")), 2),
                "risk": None if risk is None else round(clamp01(risk), 3),
                "confidence": None if confidence is None else round(clamp01(confidence), 3),
                "summary": payload_text(payload, ("summary", "description", "message"), ""),
                "metrics": compact_metrics(payload),
            }
        )
    return modules


def build_module_snapshot(
    gps_payload=None,
    gps_status="GPS_DISABLED",
    gps_age=None,
    comm_payload=None,
    comm_status="COMM_DISABLED",
    comm_age=None,
    module_entries=None,
):
    location = normalize_gps_payload(gps_payload or {}, gps_status, gps_age)
    communication = normalize_comm_payload(comm_payload or {}, comm_status, comm_age)
    modules = normalize_external_modules(module_entries or [])
    return {
        "location": location,
        "communication": communication,
        "modules": modules,
        "health": {
            "gps_live": location["status"] == "GPS_FIX",
            "comm_live": communication["status"] in ("COMM_OK", "COMM_WEAK_SIGNAL"),
            "module_count": len(modules),
            "module_ok_count": sum(1 for item in modules if item.get("status") in (JSON_OK, "OK", "ok", "online")),
            "has_location": bool(location["valid"]),
        },
    }


def flatten_module_snapshot(snapshot, translate_status=None):
    location = snapshot.get("location", {})
    communication = snapshot.get("communication", {})
    modules = snapshot.get("modules", [])
    translate = translate_status if callable(translate_status) else (lambda value: value)
    return {
        "schema_modules": snapshot,
        "location": location,
        "communication": communication,
        "external_modules": modules,
        "gps_status": translate(location.get("status", "")),
        "gps_valid": bool(location.get("valid")),
        "gps_latitude": location.get("latitude"),
        "gps_longitude": location.get("longitude"),
        "gps_speed_kmh": location.get("speed_kmh"),
        "gps_satellites": location.get("satellites"),
        "gps_age_seconds": location.get("age_seconds"),
        "comm_status": translate(communication.get("status", "")),
        "comm_module": communication.get("module"),
        "comm_operator": communication.get("operator"),
        "comm_network_type": communication.get("network_type"),
        "comm_registered": communication.get("registered"),
        "comm_csq": communication.get("csq"),
        "comm_signal_dbm": communication.get("signal_dbm"),
        "comm_upload_ok": communication.get("upload_ok"),
        "external_module_count": len(modules),
    }


def compact_metrics(payload, max_items=32):
    metrics = {}
    if not isinstance(payload, dict):
        return metrics
    for key, value in payload.items():
        if key in ("image", "frame", "base64", "raw", "embedding"):
            continue
        if isinstance(value, (int, float, bool)) or value is None:
            metrics[key] = value
        elif isinstance(value, str) and len(value) <= 120:
            metrics[key] = value
        if len(metrics) >= max_items:
            break
    return metrics


def _rounded(value, digits):
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _int_or_none(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
