import argparse
import json
import re
import time
from pathlib import Path

serial = None


def parse_args():
    parser = argparse.ArgumentParser(description="Read ADP-L610 AT status and write comm_l610.json.")
    parser.add_argument("--port", required=True, help="Serial port, for example COM5 or /dev/ttyUSB1.")
    parser.add_argument("--baud", type=int, default=115200, help="ADP-L610 serial baud rate.")
    parser.add_argument("--output", default="comm_l610.json", help="Output JSON path.")
    parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds.")
    parser.add_argument("--module", default="ADP-L610-Arduino_V2.0", help="Module name written to JSON.")
    parser.add_argument("--apn", default="", help="APN name, for example cmnet/3gnet/ctnet.")
    parser.add_argument("--once", action="store_true", help="Exit after one status write.")
    return parser.parse_args()


def write_json_atomic(path, payload):
    output_path = Path(path)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(output_path)


def read_until(ser, timeout=1.2):
    deadline = time.time() + timeout
    chunks = []
    while time.time() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", errors="ignore").strip()
        if line:
            chunks.append(line)
        if line in ("OK", "ERROR") or line.startswith("+CME ERROR"):
            break
    return chunks


def at_command(ser, command, timeout=1.2):
    ser.reset_input_buffer()
    ser.write((command + "\r\n").encode("ascii"))
    ser.flush()
    lines = read_until(ser, timeout)
    return [line for line in lines if line and line != command]


def parse_csq(lines):
    for line in lines:
        match = re.search(r"\+CSQ:\s*(\d+),(\d+)", line)
        if match:
            csq = int(match.group(1))
            ber = int(match.group(2))
            signal_dbm = None
            if 0 <= csq <= 31:
                signal_dbm = -113 + 2 * csq
            return csq, ber, signal_dbm
    return None, None, None


def parse_registration(lines):
    for line in lines:
        match = re.search(r"\+(?:CEREG|CREG):\s*(?:\d+,)?(\d+)", line)
        if match:
            code = int(match.group(1))
            return code, code in (1, 5)
    return None, False


def parse_operator(lines):
    for line in lines:
        match = re.search(r'\+COPS:\s*\d+,\d+,"([^"]+)"', line)
        if match:
            return match.group(1)
    return ""


def parse_sim_status(lines):
    for line in lines:
        match = re.search(r"\+CPIN:\s*(.+)", line)
        if match:
            return match.group(1).strip()
    return ""


def collect_status(ser, args):
    at_ok = any(line == "OK" for line in at_command(ser, "AT", 1.0))
    sim_status = parse_sim_status(at_command(ser, "AT+CPIN?", 1.0))
    csq, ber, signal_dbm = parse_csq(at_command(ser, "AT+CSQ", 1.0))
    reg_code, registered = parse_registration(at_command(ser, "AT+CEREG?", 1.0))
    if reg_code is None:
        reg_code, registered = parse_registration(at_command(ser, "AT+CREG?", 1.0))
    operator = parse_operator(at_command(ser, "AT+COPS?", 1.2))
    upload_ready = bool(at_ok and sim_status.upper() == "READY" and registered)
    return {
        "timestamp": time.time(),
        "module": args.module,
        "operator": operator,
        "network_type": "LTE Cat.1",
        "apn": args.apn,
        "sim_status": sim_status,
        "registered": registered,
        "registration_code": reg_code,
        "csq": csq,
        "ber": ber,
        "signal_dbm": signal_dbm,
        "mode": "AT",
        "upload_ok": upload_ready,
        "at_ok": at_ok,
        "last_upload_time": time.strftime("%Y-%m-%d %H:%M:%S") if upload_ready else "",
    }


def main():
    args = parse_args()
    global serial
    if serial is None:
        try:
            import serial as serial_module
            serial = serial_module
        except ImportError as exc:
            raise SystemExit("pyserial is required. Install it with: pip install pyserial") from exc
    with serial.Serial(args.port, args.baud, timeout=0.5) as ser:
        print(f"Reading ADP-L610 status from {args.port} at {args.baud} baud. Output={args.output}")
        while True:
            payload = collect_status(ser, args)
            write_json_atomic(args.output, payload)
            print(
                f"ADP at_ok={payload['at_ok']} sim={payload['sim_status'] or '-'} "
                f"registered={payload['registered']} csq={payload['csq']}"
            )
            if args.once:
                break
            time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    main()
