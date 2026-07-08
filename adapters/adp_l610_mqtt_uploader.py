import argparse
import json
import time
from pathlib import Path

from adp_l610_status_to_json import collect_status, write_json_atomic

serial = None


def parse_args():
    parser = argparse.ArgumentParser(
        description="Publish latest fatigue telemetry through ADP-L610 MQTT AT commands."
    )
    parser.add_argument("--port", default="", help="ADP-L610 AT serial port, for example COM5 or /dev/ttyUSB1.")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--telemetry-jsonl", required=True, help="Main fatigue telemetry JSONL path.")
    parser.add_argument("--comm-output", default="comm_l610.json", help="Communication status JSON output path.")
    parser.add_argument("--module", default="ADP-L610-Arduino_V2.0", help="Module name written to status JSON.")
    parser.add_argument("--host", default="", help="MQTT broker host.")
    parser.add_argument("--mqtt-port", type=int, default=1883, help="MQTT broker port.")
    parser.add_argument("--topic", default="rdk_x5/fatigue/telemetry", help="MQTT publish topic.")
    parser.add_argument("--context-id", type=int, default=1, help="Fibocom MQTT context id.")
    parser.add_argument("--qos", type=int, default=1)
    parser.add_argument("--retain", type=int, default=0)
    parser.add_argument("--ssl-mode", type=int, default=0, help="Fibocom MQTTOPEN SSL/auth mode. Use 0 for plain MQTT.")
    parser.add_argument("--apn", default="cmnet")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--max-payload-bytes", type=int, default=900)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Do not open serial. Print payload and write simulated comm JSON.")
    return parser.parse_args()


def tail_jsonl(path):
    jsonl_path = Path(path)
    if not jsonl_path.exists():
        return None
    last_line = ""
    with jsonl_path.open("rb") as f:
        f.seek(0, 2)
        pos = f.tell()
        chunk = bytearray()
        while pos > 0:
            step = min(4096, pos)
            pos -= step
            f.seek(pos)
            chunk[:0] = f.read(step)
            lines = chunk.splitlines()
            if len(lines) > 1:
                last_line = lines[-1].decode("utf-8", errors="ignore").strip()
                break
        if not last_line:
            last_line = chunk.decode("utf-8", errors="ignore").strip().splitlines()[-1] if chunk else ""
    if not last_line:
        return None
    return json.loads(last_line)


def compact_telemetry(payload):
    if not isinstance(payload, dict):
        return {}
    keys = [
        "time",
        "driver_id",
        "driver",
        "driver_status",
        "driver_session_id",
        "previous_drive_end_time",
        "current_drive_start_time",
        "current_drive_duration_text",
        "current_drive_duration_seconds",
        "fatigue_level",
        "fatigue_score",
        "dynamic_fatigue_risk_score",
        "attention_risk_level",
        "attention_risk_score",
        "danger_behavior_level",
        "danger_behavior_score",
        "alert_stage",
        "perclos20",
        "perclos60",
        "blink_rate",
        "yawn_rate",
        "microsleep_rate",
        "nod_rate",
        "gaze_state",
        "pose_state",
        "quality_state",
        "monitor_loss_active",
        "monitor_loss_duration_seconds",
        "comm_status",
        "comm_csq",
        "comm_signal_dbm",
    ]
    return {key: payload.get(key) for key in keys if key in payload}


def encode_payload(payload, max_bytes):
    compact = compact_telemetry(payload)
    # ASCII JSON is safer for AT command paths and Windows terminals; JSON parsers
    # recover the original Chinese strings from the \uXXXX escapes.
    encoded = json.dumps(compact, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(encoded) <= max_bytes:
        return encoded
    reduced = {
        "time": compact.get("time"),
        "driver_id": compact.get("driver_id"),
        "duration": compact.get("current_drive_duration_text"),
        "fatigue_level": compact.get("fatigue_level"),
        "fatigue_score": compact.get("fatigue_score"),
        "attention": compact.get("attention_risk_level"),
        "attention_score": compact.get("attention_risk_score"),
        "alert": compact.get("alert_stage"),
        "perclos20": compact.get("perclos20"),
        "yawn_rate": compact.get("yawn_rate"),
        "nod_rate": compact.get("nod_rate"),
    }
    encoded = json.dumps(reduced, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(encoded) <= max_bytes:
        return encoded
    minimal = {
        "t": reduced.get("time"),
        "id": reduced.get("driver_id"),
        "f": reduced.get("fatigue_level"),
        "fs": reduced.get("fatigue_score"),
        "a": reduced.get("attention"),
    }
    encoded = json.dumps(minimal, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(encoded) <= max_bytes:
        return encoded
    tiny = {
        "id": reduced.get("driver_id"),
        "f": reduced.get("fatigue_level"),
        "fs": reduced.get("fatigue_score"),
    }
    encoded = json.dumps(tiny, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    if len(encoded) <= max_bytes:
        return encoded
    # Keep the MQTT payload valid JSON even with an unusually small byte limit.
    return b"{}"


def read_until(ser, timeout=3.0, stop_tokens=None):
    stop_tokens = stop_tokens or ("OK", "ERROR")
    deadline = time.time() + timeout
    lines = []
    while time.time() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", errors="ignore").strip()
        if not line:
            continue
        lines.append(line)
        if line == ">" or line in stop_tokens or line.startswith("+CME ERROR"):
            break
    return lines


def at_command(ser, command, timeout=3.0, stop_tokens=None):
    ser.reset_input_buffer()
    ser.write((command + "\r\n").encode("ascii"))
    ser.flush()
    lines = read_until(ser, timeout, stop_tokens)
    return [line for line in lines if line != command]


def lines_ok(lines):
    return any(line == "OK" for line in lines)


def ensure_mqtt_open(ser, args):
    at_command(ser, "AT", 1.0)
    at_command(ser, f'AT+MIPCALL=1,"{args.apn}"' if args.apn else "AT+MIPCALL=1", 8.0)
    lines = at_command(
        ser,
        f'AT+MQTTOPEN={args.context_id},"{args.host}",{args.mqtt_port},0,300,{args.ssl_mode}',
        20.0,
        stop_tokens=("OK", "ERROR", f"+MQTTOPEN: {args.context_id},1"),
    )
    return lines_ok(lines) or any(f"+MQTTOPEN: {args.context_id},1" in line for line in lines), lines


def mqtt_publish(ser, args, payload_bytes):
    command = f'AT+MQTTPUB={args.context_id},"{args.topic}",{args.qos},{args.retain},{len(payload_bytes)}'
    lines = at_command(ser, command, 5.0, stop_tokens=(">", "ERROR"))
    if not any(line == ">" for line in lines):
        return False, lines
    ser.write(payload_bytes)
    ser.write(b"\r\n")
    ser.flush()
    result = read_until(ser, 12.0, stop_tokens=("OK", "ERROR", f"+MQTTPUB: {args.context_id},1"))
    ok = lines_ok(result) or any(f"+MQTTPUB: {args.context_id},1" in line for line in result)
    return ok, lines + result


def status_payload(args, upload_ok, last_error="", status=None):
    payload = {
        "timestamp": time.time(),
        "module": args.module,
        "network_type": "LTE Cat.1",
        "apn": args.apn,
        "mode": "MQTT_AT_DRY_RUN" if args.dry_run else "MQTT_AT",
        "upload_ok": bool(upload_ok),
        "last_upload_time": time.strftime("%Y-%m-%d %H:%M:%S") if upload_ok else "",
        "mqtt_host": args.host,
        "mqtt_port": args.mqtt_port,
        "mqtt_topic": args.topic,
        "last_error": last_error,
    }
    if isinstance(status, dict):
        payload.update({key: value for key, value in status.items() if key not in payload or payload[key] in ("", None)})
        payload["upload_ok"] = bool(upload_ok)
        payload["mode"] = "MQTT_AT_DRY_RUN" if args.dry_run else "MQTT_AT"
        if upload_ok:
            payload["last_upload_time"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return payload


def upload_once(ser, args):
    latest = tail_jsonl(args.telemetry_jsonl)
    if latest is None:
        write_json_atomic(args.comm_output, status_payload(args, False, "telemetry jsonl missing or empty"))
        return False
    payload_bytes = encode_payload(latest, args.max_payload_bytes)
    if args.dry_run:
        print(payload_bytes.decode("utf-8", errors="ignore"))
        write_json_atomic(args.comm_output, status_payload(args, True))
        return True
    opened, open_lines = ensure_mqtt_open(ser, args)
    if not opened:
        write_json_atomic(args.comm_output, status_payload(args, False, "mqtt open failed: " + " | ".join(open_lines)))
        return False
    ok, pub_lines = mqtt_publish(ser, args, payload_bytes)
    try:
        status = collect_status(ser, args)
    except Exception:
        status = {}
    write_json_atomic(args.comm_output, status_payload(args, ok, "" if ok else "mqtt publish failed: " + " | ".join(pub_lines), status))
    return ok


def main():
    args = parse_args()
    if not args.dry_run and not args.port:
        raise SystemExit("--port is required unless --dry-run is used")
    if not args.host and not args.dry_run:
        raise SystemExit("--host is required for real MQTT upload")
    global serial
    if serial is None and not args.dry_run:
        try:
            import serial as serial_module
            serial = serial_module
        except ImportError as exc:
            raise SystemExit("pyserial is required. Install it with: pip install pyserial") from exc
    ser_ctx = None if args.dry_run else serial.Serial(args.port, args.baud, timeout=0.5)
    try:
        while True:
            ok = upload_once(ser_ctx, args)
            print(f"L610 MQTT upload {'OK' if ok else 'FAILED'}")
            if args.once:
                break
            time.sleep(max(1.0, args.interval))
    finally:
        if ser_ctx is not None:
            ser_ctx.close()


if __name__ == "__main__":
    main()
