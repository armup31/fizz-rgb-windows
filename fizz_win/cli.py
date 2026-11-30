import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any, Optional

from .daemon import DEFAULT_HOST, DEFAULT_PORT, run_daemon
from .tray_windows import get_windows_autostart, set_windows_autostart
from .hid_windows import IS_WINDOWS, WindowsHidTransport, enumerate_k617_devices, score_device_candidate
from .protocol import KEY_COUNT, PERKEY_HEADER, PERKEY_PACKET_LEN, PID, SINODRAGON_LED_COUNT, VID, encode_per_key_frame


def api_call(method: str, path: str, payload: Optional[dict] = None, port: int = DEFAULT_PORT) -> Any:
    url = f"http://{DEFAULT_HOST}:{port}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError:
        print(f"Error: Fizz K617 daemon is not running on http://{DEFAULT_HOST}:{port}", file=sys.stderr)
        sys.exit(1)


def cmd_probe() -> None:
    if not IS_WINDOWS:
        print("HID probe requires Windows. On non-Windows hosts, run daemon with --mock.")
        return
    devices = enumerate_k617_devices(VID, PID)
    if not devices:
        print(f"No Redragon Fizz K617 (VID 0x{VID:04X}, PID 0x{PID:04X}) HID devices found.")
        return

    devices.sort(key=score_device_candidate, reverse=True)
    print(f"Found {len(devices)} HID interface(s) for {VID:04X}:{PID:04X}:")
    for i, d in enumerate(devices):
        score = score_device_candidate(d)
        print(
            f"  [{i}] UsagePage=0x{d.usage_page:04X} Usage=0x{d.usage:04X} "
            f"FeatureLen={d.feature_report_len} Score={score}\n"
            f"      Path={d.path}"
        )

    transport = WindowsHidTransport()
    if transport.connect():
        test_frame = encode_per_key_frame([(217, 48, 54)] * KEY_COUNT)
        ok = transport.send_feature_report(test_frame)
        print(f"Test 382-byte HidD_SetFeature send: {'OK' if ok else 'FAILED (' + str(transport.last_error) + ')'}")
        transport.disconnect()
    else:
        print(f"Could not open HID device: {transport.last_error}")


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="fizz", description="Redragon Fizz K617 Windows RGB Controller")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show daemon and keyboard status")
    sub.add_parser("probe", help="Probe Windows HID interfaces for K617 (258A:0049)")
    p_scan = sub.add_parser("scan-leds", help="Light up raw Sinodragon matrix positions one by one")
    p_scan.add_argument("--start", type=int, default=0)
    p_scan.add_argument("--end", type=int, default=95)

    p_set = sub.add_parser("set", help="Set a solid color (#RRGGBB or name)")
    p_set.add_argument("color")

    p_eff = sub.add_parser("effect", help="Manage lighting effects")
    eff_sub = p_eff.add_subparsers(dest="eff_cmd", required=True)
    eff_sub.add_parser("list", help="List available effects")
    p_run = eff_sub.add_parser("run", help="Run an effect")
    p_run.add_argument("name")
    p_run.add_argument("--speed", type=float)
    p_run.add_argument("--brightness", type=float)
    p_run.add_argument("--color", type=str)
    p_run.add_argument("--direction", choices=["left", "right"])
    p_run.add_argument("--tonality", choices=["original", "vivid", "neon", "pastel", "mono"])
    p_run.add_argument("--vibrancy", type=float)
    eff_sub.add_parser("stop", help="Turn off LEDs")

    p_prof = sub.add_parser("profile", help="Manage saved profiles")
    prof_sub = p_prof.add_subparsers(dest="prof_cmd", required=True)
    prof_sub.add_parser("list", help="List profiles")
    p_psave = prof_sub.add_parser("save", help="Save current state as a profile")
    p_psave.add_argument("name")
    p_pact = prof_sub.add_parser("activate", help="Activate a saved profile")
    p_pact.add_argument("name")
    p_pdel = prof_sub.add_parser("delete", help="Delete a saved profile")
    p_pdel.add_argument("name")

    p_daemon = sub.add_parser("daemon", help="Manage the background daemon")
    daemon_sub = p_daemon.add_subparsers(dest="daemon_cmd", required=True)
    p_dstart = daemon_sub.add_parser("start", help="Start the daemon")
    p_dstart.add_argument("--mock", action="store_true", help="Run without physical K617 hardware")
    p_dstart.add_argument("--tray", action="store_true", help="Show Windows system tray icon")
    p_dstart.add_argument("--open-ui", action="store_true", help="Open desktop app window")
    daemon_sub.add_parser("stop", help="Stop the running daemon cleanly")

    p_auto = sub.add_parser("autostart", help="Configure high-priority Windows startup")
    p_auto.add_argument("state", choices=["on", "off", "status"])

    args = parser.parse_args(argv)

    if args.cmd == "autostart":
        if args.state == "status":
            print("Autostart:", "ON" if get_windows_autostart() else "OFF")
        elif args.state == "on":
            ok = set_windows_autostart(True)
            print("Enabled priority Windows startup (00_FizzK617)." if ok else "Windows only.")
        else:
            set_windows_autostart(False)
            print("Disabled Windows startup.")
        return

    if args.cmd == "probe":
        cmd_probe()
        return

    if args.cmd == "scan-leds":
        import time
        if not IS_WINDOWS:
            print("scan-leds requires Windows with the K617 connected.")
            return
        transport = WindowsHidTransport()
        if not transport.connect():
            print(f"Could not open K617: {transport.last_error}")
            return
        try:
            for pos in range(max(0, args.start), min(SINODRAGON_LED_COUNT, args.end + 1)):
                buf = bytearray(PERKEY_PACKET_LEN)
                buf[0:4] = PERKEY_HEADER
                off = 4 + pos * 3
                buf[off : off + 3] = bytes([255, 255, 255])
                transport.send_feature_report(bytes(buf))
                print(f"Matrix pos {pos:2d} (col {pos // 6}, row {pos % 6}) -> lit WHITE")
                time.sleep(0.45)
        except KeyboardInterrupt:
            pass
        finally:
            transport.disconnect()
        return

    if args.cmd == "daemon":
        if args.daemon_cmd == "start":
            run_daemon(port=args.port, mock=args.mock, with_tray=args.tray, open_ui=args.open_ui)
            return
        if args.daemon_cmd == "stop":
            api_call("POST", "/api/shutdown", {}, port=args.port)
            print("Daemon stopped.")
            return

    if args.cmd == "status":
        print(json.dumps(api_call("GET", "/api/status", port=args.port), indent=2))
        return

    if args.cmd == "set":
        res = api_call("POST", "/api/solid", {"color": args.color}, port=args.port)
        print(f"Solid color set to {res['effect']['color']}")
        return

    if args.cmd == "effect":
        if args.eff_cmd == "list":
            res = api_call("GET", "/api/effects", port=args.port)
            for item in res["effects"]:
                print(f"{item['id']:22s} [{item['category']:9s}] {item['name']}")
            return
        if args.eff_cmd == "stop":
            api_call("POST", "/api/effect/stop", {}, port=args.port)
            print("Effect stopped.")
            return
        if args.eff_cmd == "run":
            body = {"effect": args.name}
            for field in ("speed", "brightness", "color", "direction", "tonality", "vibrancy"):
                val = getattr(args, field, None)
                if val is not None:
                    body[field] = val
            res = api_call("POST", "/api/effect/run", body, port=args.port)
            print(f"Running effect: {res['effect']['id']}")
            return

    if args.cmd == "profile":
        if args.prof_cmd == "list":
            res = api_call("GET", "/api/profiles", port=args.port)
            for k, v in res["profiles"].items():
                marker = "*" if k == res.get("lastActive") else " "
                print(f"{marker} {k}: {v.get('effect')} ({v.get('color')})")
            return
        if args.prof_cmd == "save":
            api_call("POST", "/api/profiles/save", {"name": args.name}, port=args.port)
            print(f"Saved profile: {args.name}")
            return
        if args.prof_cmd == "activate":
            api_call("POST", "/api/profiles/activate", {"name": args.name}, port=args.port)
            print(f"Activated profile: {args.name}")
            return
        if args.prof_cmd == "delete":
            res = api_call("POST", "/api/profiles/delete", {"name": args.name}, port=args.port)
            print("Deleted." if res.get("deleted") else "Profile not found.")
            return


if __name__ == "__main__":
    main()
