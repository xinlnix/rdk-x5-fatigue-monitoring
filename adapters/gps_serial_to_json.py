import argparse
import json
import time
from pathlib import Path

serial = None


def parse_args():
    parser = argparse.ArgumentParser(description="Read GPS/BeiDou NMEA serial data and write gps_live.json.")
    parser.add_argument("--port", required=True, help="Serial port, for example COM6 or /dev/ttyUSB0.")
    parser.add_argument("--baud", type=int, default=9600, help="GPS serial baud rate. ATGM336H is usually 9600.")
    parser.add_argument("--output", default="gps_live.json", help="Output JSON path.")
    parser.add_argument("--interval", type=float, default=1.0, help="Minimum JSON update interval in seconds.")
    parser.add_argument("--source", default="ATGM336H", help="GPS module name written to JSON.")
    parser.add_argument("--once", action="store_true", help="Exit after the first valid JSON write.")
    return parser.parse_args()


def nmea_latlon_to_deg(value, direction):
    if not value or not direction:
        return None
    try:
        raw = float(value)
    except ValueError:
        return None
    degrees = int(raw // 100)
    minutes = raw - degrees * 100
    result = degrees + minutes / 60.0
    if direction in ("S", "W"):
        result = -result
    return result


def parse_rmc(fields):
    if len(fields) < 10:
        return {}
    status = fields[2].upper() == "A"
    lat = nmea_latlon_to_deg(fields[3], fields[4].upper())
    lon = nmea_latlon_to_deg(fields[5], fields[6].upper())
    speed_kmh = None
    course = None
    try:
        if fields[7]:
            speed_kmh = float(fields[7]) * 1.852
    except ValueError:
        pass
    try:
        if fields[8]:
            course = float(fields[8])
    except ValueError:
        pass
    return {
        "valid": status and lat is not None and lon is not None,
        "latitude": lat,
        "longitude": lon,
        "speed_kmh": speed_kmh,
        "course_deg": course,
        "gps_time": fields[1],
        "gps_date": fields[9],
    }


def parse_gga(fields):
    if len(fields) < 10:
        return {}
    lat = nmea_latlon_to_deg(fields[2], fields[3].upper())
    lon = nmea_latlon_to_deg(fields[4], fields[5].upper())
    fix_quality = fields[6]
    satellites = None
    hdop = None
    altitude = None
    try:
        satellites = int(fields[7]) if fields[7] else None
    except ValueError:
        pass
    try:
        hdop = float(fields[8]) if fields[8] else None
    except ValueError:
        pass
    try:
        altitude = float(fields[9]) if fields[9] else None
    except ValueError:
        pass
    return {
        "valid": fix_quality not in ("", "0") and lat is not None and lon is not None,
        "latitude": lat,
        "longitude": lon,
        "satellites": satellites,
        "hdop": hdop,
        "altitude_m": altitude,
        "gps_time": fields[1],
        "fix_quality": fix_quality,
    }


def parse_nmea(line):
    line = line.strip()
    if not line.startswith("$"):
        return {}
    body = line[1:].split("*", 1)[0]
    fields = body.split(",")
    if not fields:
        return {}
    sentence = fields[0].upper()
    if sentence.endswith("RMC"):
        return parse_rmc(fields)
    if sentence.endswith("GGA"):
        return parse_gga(fields)
    return {}


def merge_location(previous, update):
    merged = dict(previous)
    for key, value in update.items():
        if value is not None and value != "":
            merged[key] = value
    return merged


def write_json_atomic(path, payload):
    output_path = Path(path)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(output_path)


def main():
    args = parse_args()
    global serial
    if serial is None:
        try:
            import serial as serial_module
            serial = serial_module
        except ImportError as exc:
            raise SystemExit("pyserial is required. Install it with: pip install pyserial") from exc
    location = {
        "source": args.source,
        "valid": False,
        "latitude": None,
        "longitude": None,
        "speed_kmh": None,
        "course_deg": None,
        "satellites": None,
        "hdop": None,
        "altitude_m": None,
    }
    last_write = 0.0
    with serial.Serial(args.port, args.baud, timeout=1.0) as ser:
        print(f"Reading GPS NMEA from {args.port} at {args.baud} baud. Output={args.output}")
        while True:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("ascii", errors="ignore").strip()
            update = parse_nmea(line)
            if not update:
                continue
            location = merge_location(location, update)
            now = time.time()
            has_fix = bool(location.get("valid") and location.get("latitude") is not None and location.get("longitude") is not None)
            if now - last_write >= args.interval or (args.once and has_fix):
                payload = dict(location)
                payload.update(
                    {
                        "timestamp": now,
                        "source": args.source,
                        "valid": has_fix,
                        "raw_line": line,
                    }
                )
                write_json_atomic(args.output, payload)
                last_write = now
                print(
                    f"GPS valid={payload['valid']} lat={payload.get('latitude')} "
                    f"lon={payload.get('longitude')} sats={payload.get('satellites')}"
                )
                if args.once and has_fix:
                    break


if __name__ == "__main__":
    main()
