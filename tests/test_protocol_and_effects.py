import json
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

from fizz_win.daemon import FizzDaemon, ProfileStore, SettingsStore, build_http_server
from fizz_win.effects import EFFECT_BY_ID, EFFECT_CATALOG, EffectEngine, OFF
from fizz_win.hid_windows import HidDeviceInfo, MockHidTransport, score_device_candidate
from fizz_win.protocol import (
    K617_LAYOUT,
    KEY_COUNT,
    KEY_ID_TO_INDEX,
    PERKEY_HEADER,
    PERKEY_PACKET_LEN,
    apply_tonality,
    encode_per_key_frame,
    parse_color,
)


class TestProtocol(unittest.TestCase):
    def test_key_count_and_unique_positions(self) -> None:
        self.assertEqual(KEY_COUNT, 61)
        positions = [k.sinodragon_pos for k in K617_LAYOUT]
        self.assertEqual(len(positions), len(set(positions)))

    def test_exact_382_byte_packet_encoding(self) -> None:
        colors = [(0, 0, 0)] * KEY_COUNT
        colors[KEY_ID_TO_INDEX["Escape"]] = (255, 10, 20)
        colors[KEY_ID_TO_INDEX["W"]] = (1, 2, 3)
        colors[KEY_ID_TO_INDEX["Space"]] = (100, 150, 200)
        colors[KEY_ID_TO_INDEX["RShift"]] = (12, 34, 56)

        frame = encode_per_key_frame(colors)
        self.assertEqual(len(frame), PERKEY_PACKET_LEN)
        self.assertEqual(frame[0:4], PERKEY_HEADER)
        self.assertEqual(list(frame[4 + 1 * 3 : 4 + 1 * 3 + 3]), [255, 10, 20])
        self.assertEqual(list(frame[4 + 0 * 3 : 4 + 0 * 3 + 3]), [255, 10, 20])
        self.assertEqual(list(frame[4 + 14 * 3 : 4 + 14 * 3 + 3]), [1, 2, 3])
        self.assertEqual(list(frame[4 + 35 * 3 : 4 + 35 * 3 + 3]), [100, 150, 200])
        self.assertEqual(list(frame[4 + 82 * 3 : 4 + 82 * 3 + 3]), [12, 34, 56])
        self.assertTrue(all(b == 0 for b in frame[292:382]))

    def test_color_and_tonality(self) -> None:
        self.assertEqual(parse_color("#00ff80"), (0, 255, 128))
        self.assertEqual(parse_color("cyan"), (0, 255, 255))
        mono = apply_tonality((255, 0, 0), tonality="mono")
        self.assertEqual(mono[0], mono[1])
        self.assertEqual(mono[1], mono[2])
        self.assertEqual(apply_tonality((200, 100, 50), tonality="original", vibrancy=1.0, brightness=1.0), (200, 100, 50))
        self.assertEqual(apply_tonality((200, 100, 50), tonality="original", vibrancy=1.0, brightness=0.5), (100, 50, 25))
        self.assertEqual(apply_tonality((200, 100, 50), tonality="vivid", vibrancy=1.4, brightness=0.0), (0, 0, 0))
        for tonality in ("original", "vivid", "neon", "pastel", "mono"):
            self.assertEqual(apply_tonality((0, 0, 0), tonality=tonality, vibrancy=1.4, brightness=1.0), (0, 0, 0))

    def test_windows_hid_candidate_scoring(self) -> None:
        boot_kbd = HidDeviceInfo(r"\\?\hid#vid_258a&pid_0049&mi_00#1", 0x258A, 0x0049, 1, 0x0001, 0x0006, 0, 1, 8)
        vendor_other = HidDeviceInfo(r"\\?\hid#vid_258a&pid_0049&mi_01&col01#2", 0x258A, 0x0049, 1, 0xFF00, 0x0001, 1032, 0, 0)
        vendor_perkey = HidDeviceInfo(r"\\?\hid#vid_258a&pid_0049&mi_01&col02#3", 0x258A, 0x0049, 1, 0xFF00, 0x0002, 382, 0, 0)
        ranked = sorted([boot_kbd, vendor_other, vendor_perkey], key=score_device_candidate, reverse=True)
        self.assertEqual(ranked[0].path, vendor_perkey.path)


class TestEffectsAndDaemon(unittest.TestCase):
    def test_capability_matrix_logic(self) -> None:
        self.assertNotIn("spectrum", EFFECT_BY_ID["rd-stream"]["supports"])
        self.assertNotIn("color", EFFECT_BY_ID["rd-stream"]["supports"])
        self.assertNotIn("speed", EFFECT_BY_ID["rd-normally-on"]["supports"])
        self.assertIn("color", EFFECT_BY_ID["theme-fps"]["supports"])
        self.assertIn("color", EFFECT_BY_ID["theme-moba"]["supports"])
        self.assertIn("color", EFFECT_BY_ID["theme-coding"]["supports"])
        self.assertNotIn("speed", EFFECT_BY_ID["audio-vu"]["supports"])
        self.assertNotIn("color", EFFECT_BY_ID["video-ambilight"]["supports"])
        self.assertEqual(EFFECT_BY_ID["game-pong"]["supports"], ["speed", "brightness"])

    def test_every_effect_declared_controls_affect_output(self) -> None:
        self.assertGreaterEqual(len(EFFECT_CATALOG), 68)
        for item in EFFECT_CATALOG:
            eid = item["id"]
            sup = set(item["supports"])
            if "color" in sup:
                e1, e2 = EffectEngine(), EffectEngine()
                e1.configure(effect_id=eid, color=(255, 0, 0), colorful=False)
                e2.configure(effect_id=eid, color=(0, 0, 255), colorful=False)
                e1._transition_pending = e2._transition_pending = False
                for e in (e1, e2):
                    e._audio.sample = lambda _now: (0.8, 0.9, [0.75] * 15)
                    e._sys.read_cursor_norm = lambda _now: (0.5, 0.5)
                    e.on_key_press(KEY_ID_TO_INDEX["W"], now=10.0)
                f1, f2, t = e1.render(10.05), e2.render(10.05), 10.1
                while f1 == f2 and t < 13.5:
                    f1, f2 = e1.render(t), e2.render(t)
                    t += 0.08
                e1.shutdown()
                e2.shutdown()
                self.assertNotEqual(f1, f2, msg=f"Color had no effect on {eid}")
            if "direction" in sup:
                e1, e2 = EffectEngine(), EffectEngine()
                e1.configure(effect_id=eid, direction="right")
                e2.configure(effect_id=eid, direction="left")
                e1._transition_pending = e2._transition_pending = False
                e1._start = e2._start = 10.0
                diff = False
                for ts in (10.35, 10.75, 11.15, 11.6):
                    if e1.render(ts) != e2.render(ts):
                        diff = True
                        break
                e1.shutdown()
                e2.shutdown()
                self.assertTrue(diff, msg=f"Direction had no effect on {eid}")

    def test_reactive_effects_idle_pure_black_and_transition_sweep(self) -> None:
        for eid in ("rd-trace", "rd-ripple", "rd-swift", "reactive-ripple", "reactive-spark", "typing-heatmap", "kpm-tachometer"):
            engine = EffectEngine()
            engine.configure(effect_id=eid)
            _ = engine.render(100.0)
            mid = engine.render(100.18)
            self.assertTrue(any(c != OFF for c in mid), msg=f"{eid} transition sweep did not illuminate")
            settled = engine.render(100.6)
            engine.shutdown()
            self.assertEqual(settled, [OFF] * KEY_COUNT, msg=f"{eid} did not settle to pure black")

    def test_all_68_effects_render_61_valid_rgb_tuples(self) -> None:
        engine = EffectEngine()
        t = 100.0
        for item in EFFECT_CATALOG:
            for colorful in (True, False):
                engine.configure(effect_id=item["id"], speed=1.2, brightness=0.9, colorful=colorful)
                engine.on_key_press(KEY_ID_TO_INDEX["W"], now=t)
                engine.on_key_press(KEY_ID_TO_INDEX["D"], now=t)
                frame = engine.render(t)
                t += 0.033
                self.assertEqual(len(frame), KEY_COUNT, msg=f"Effect failed: {item['id']}")
                for r, g, b in frame:
                    self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)
        engine.shutdown()

    def test_daemon_http_settings_logo_and_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ProfileStore(Path(td) / "profiles.json")
            settings = SettingsStore(Path(td) / "settings.json")
            transport = MockHidTransport()
            daemon = FizzDaemon(transport=transport, profile_store=store, settings_store=settings, fps=30.0)
            daemon.start()
            server = build_http_server(daemon, host="127.0.0.1", port=0)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                time.sleep(0.12)
                self.assertGreater(transport.frames_sent, 0)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/logo.png") as r:
                    self.assertEqual(r.status, 200)
                    self.assertGreater(len(r.read()), 1000)

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/settings",
                    data=json.dumps({"closeBehavior": "tray", "windowWidth": 920, "windowHeight": 640}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as r:
                    s = json.loads(r.read().decode("utf-8"))
                    self.assertEqual(s["closeBehavior"], "tray")
                    self.assertEqual(s["windowWidth"], 920)
                    self.assertEqual(s["windowHeight"], 640)
                reloaded_settings = SettingsStore(Path(td) / "settings.json").get_all()
                self.assertEqual(reloaded_settings["windowWidth"], 920)
                self.assertEqual(reloaded_settings["windowHeight"], 640)

                daemon.save_profile("night")
                reloaded = ProfileStore(Path(td) / "profiles.json")
                self.assertIn("night", reloaded.list_profiles())
            finally:
                server.shutdown()
                server.server_close()
                daemon.stop()

    def test_key_capture_gating_and_nonblocking_frame_pacing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = ProfileStore(Path(td) / "profiles.json")
            settings = SettingsStore(Path(td) / "settings.json")
            transport = MockHidTransport()
            daemon = FizzDaemon(transport=transport, profile_store=store, settings_store=settings, fps=30.0)
            daemon.start()
            try:
                # Default rd-stream does not need key polling
                self.assertFalse(daemon.engine.needs_key_capture())
                self.assertFalse(daemon._key_capture._active.is_set())

                # Switching to reactive effect activates key capture
                daemon.run_effect({"effect": "reactive-ripple"})
                self.assertTrue(daemon.engine.needs_key_capture())
                self.assertTrue(daemon._key_capture._active.is_set())

                # Stopping effect pauses key capture again
                daemon.stop_effect()
                self.assertFalse(daemon._key_capture._active.is_set())

                # Running rd-stream maintains steady ~30fps pacing
                daemon.run_effect({"effect": "rd-stream"})
                start_frames = transport.frames_sent
                time.sleep(0.55)
                sent = transport.frames_sent - start_frames
                self.assertGreaterEqual(sent, 13, msg=f"Expected ~16 frames in 0.55s at 30fps, got {sent}")
            finally:
                daemon.stop()


if __name__ == "__main__":
    unittest.main()
