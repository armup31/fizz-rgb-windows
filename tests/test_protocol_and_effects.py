import json
import tempfile
import threading
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path

from fizz_win.daemon import FizzDaemon, ProfileStore, SettingsStore, build_http_server
from fizz_win.effects import EFFECT_BY_ID, EFFECT_CATALOG, EffectEngine, OFF
from fizz_win.hid_windows import HidDeviceInfo, MockHidTransport, score_device_candidate
from fizz_win.key_capture_windows import (
    RI_KEY_E0,
    VK_CONTROL,
    VK_LCONTROL,
    VK_LMENU,
    VK_LSHIFT,
    VK_MENU,
    VK_RCONTROL,
    VK_RMENU,
    VK_RSHIFT,
    VK_SHIFT,
    WindowsKeyCapture,
    device_path_matches_vid_pid,
    resolve_raw_vk,
)
from fizz_win.sensors_windows import _FftAnalyzer
from fizz_win.tray_windows import _TrayMenuLayout, _compute_popup_pos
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
from fizz_win.updater import COMMIT_MARKER_FILE, GitHubUpdater, _git_blob_sha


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

    def test_raw_input_device_filter_and_vk_resolution(self) -> None:
        self.assertTrue(device_path_matches_vid_pid(r"\\?\HID#VID_258A&PID_0049&MI_00#7&1234&0&0000#{884b96c3}"))
        self.assertFalse(device_path_matches_vid_pid(r"\\?\HID#VID_046D&PID_C52B&MI_00#7&1234&0&0000#{884b96c3}"))
        self.assertFalse(device_path_matches_vid_pid(r"\\?\ACPI#MSFT0001#4&1234&0#{884b96c3}"))
        self.assertEqual(resolve_raw_vk(VK_SHIFT, 0x2A, 0), VK_LSHIFT)
        self.assertEqual(resolve_raw_vk(VK_SHIFT, 0x36, 0), VK_RSHIFT)
        self.assertEqual(resolve_raw_vk(VK_CONTROL, 0x1D, 0), VK_LCONTROL)
        self.assertEqual(resolve_raw_vk(VK_CONTROL, 0x1D, RI_KEY_E0), VK_RCONTROL)
        self.assertEqual(resolve_raw_vk(VK_MENU, 0x38, 0), VK_LMENU)
        self.assertEqual(resolve_raw_vk(VK_MENU, 0x38, RI_KEY_E0), VK_RMENU)

        events = []
        cap = WindowsKeyCapture(on_press=lambda idx: events.append(("down", idx)), on_release=lambda idx: events.append(("up", idx)))
        cap._emit_key_event(0x57, False)
        cap._emit_key_event(0x57, False)  # repeat suppressed
        cap._emit_key_event(0x57, True)
        self.assertEqual(events, [("down", KEY_ID_TO_INDEX["W"]), ("up", KEY_ID_TO_INDEX["W"])])

    def test_tray_menu_layout_and_popup_clamping(self) -> None:
        layout = _TrayMenuLayout(120)
        # Header and separator should not hit items; each row center hits its index
        self.assertEqual(layout.hit_test(layout.width // 2, 10), -1)
        self.assertEqual(layout.hit_test(layout.width // 2, layout.sep_y), -1)
        for i, (_iid, _lbl, top, bottom) in enumerate(layout.rows):
            self.assertEqual(layout.hit_test(layout.width // 2, (top + bottom) // 2), i)
        # Popup above bottom taskbar clamps inside work area
        x, y = _compute_popup_pos(1910, 1060, layout.width, layout.height, (0, 0, 1920, 1032), layout.gap)
        self.assertEqual(x, 1920 - layout.width - layout.gap)
        self.assertEqual(y, 1032 - layout.height - layout.gap)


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
                    e._fft_audio.sample = lambda _now: (0.8, 0.9, [0.75] * 15, 0.85, 0.65, 0.45)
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

    def test_fft_analyzer_separates_bass_and_treble(self) -> None:
        import math

        sr = 48000
        a_bass = _FftAnalyzer(fft_size=1024, sample_rate=sr, band_count=15)
        bass_sig = [0.6 * math.sin(2.0 * math.pi * 100.0 * i / sr) for i in range(1024)]
        _, _, _, bass_lo, mid_lo, treb_lo = a_bass.process(bass_sig)
        self.assertGreater(bass_lo, treb_lo)
        self.assertGreater(bass_lo, mid_lo)

        a_hi = _FftAnalyzer(fft_size=1024, sample_rate=sr, band_count=15)
        hi_sig = [0.6 * math.sin(2.0 * math.pi * 6000.0 * i / sr) for i in range(1024)]
        _, _, _, bass_hi, mid_hi, treb_hi = a_hi.process(hi_sig)
        self.assertGreater(treb_hi, bass_hi)
        self.assertGreater(treb_hi, mid_hi)

    def test_overlay_layering_fft_live_and_diagnostics(self) -> None:
        # FFT effects live in 'live' and the temporary 'new' tab is gone
        self.assertFalse(any(e["category"] == "new" for e in EFFECT_CATALOG))
        for eid in ("fft-bars", "fft-bass", "fft-wave"):
            self.assertEqual(EFFECT_BY_ID[eid]["category"], "live")

        # Universal overlay layers cleanly on top of any non-reactive base effect
        eng = EffectEngine()
        for base_id in ("rd-normally-on", "theme-aurora", "custom"):
            eng.configure(effect_id=base_id, color=(100, 0, 200), colorful=False, overlay="ripple")
            eng._transition_pending = False
            if base_id == "custom":
                eng.set_custom_frame([(40, 80, 120)] * KEY_COUNT)
            idle = eng.render(50.0)
            self.assertTrue(any(c != OFF for c in idle), msg=f"{base_id} idle base should stay lit")
            eng.on_key_press(KEY_ID_TO_INDEX["W"], now=50.01)
            hit = eng.render(50.02)
            self.assertNotEqual(hit, idle, msg=f"overlay failed to brighten {base_id}")
        eng.shutdown()

        # Overlay toggles Raw Input gating, persists in profiles, and diagnostics responds
        with tempfile.TemporaryDirectory() as td:
            settings = SettingsStore(Path(td) / "settings.json")
            self.assertFalse(settings.get_all()["startMinimized"])
            daemon = FizzDaemon(
                transport=MockHidTransport(),
                profile_store=ProfileStore(Path(td) / "profiles.json"),
                settings_store=settings,
                fps=30.0,
            )
            daemon.start()
            server = build_http_server(daemon, host="127.0.0.1", port=0)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                daemon.run_effect({"effect": "rd-stream", "overlay": "none"})
                self.assertFalse(daemon._key_capture._active.is_set())
                daemon.run_effect({"effect": "rd-stream", "overlay": "spark"})
                self.assertTrue(daemon._key_capture._active.is_set())
                daemon.save_profile("stream_spark")
                daemon.run_effect({"effect": "rd-stream", "overlay": "none"})
                self.assertFalse(daemon._key_capture._active.is_set())
                daemon.activate_profile("stream_spark")
                self.assertEqual(daemon.status()["effect"]["overlay"], "spark")
                self.assertTrue(daemon._key_capture._active.is_set())

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/diagnostics") as r:
                    d = json.loads(r.read().decode("utf-8"))
                    self.assertIn("fpsActual", d)
                    self.assertIn("screenBackend", d)
                    self.assertIn("framesSent", d)
                    self.assertIn("logPath", d)
            finally:
                server.shutdown()
                server.server_close()
                daemon.stop()

    def test_updater_zip_check_dismiss_and_apply(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app_dir = Path(td) / "app"
            (app_dir / "fizz_win" / "effects" / "community").mkdir(parents=True)
            init_file = app_dir / "fizz_win" / "__init__.py"
            init_file.write_text('__version__ = "1.0.0"\n', encoding="utf-8")
            (app_dir / "launcher.pyw").write_text("# old launcher\n", encoding="utf-8")
            user_fx = app_dir / "fizz_win" / "effects" / "community" / "my_fx.py"
            user_fx.write_text("# keep user community effect\n", encoding="utf-8")

            sha_v1 = "1" * 40
            sha_v2 = "2" * 40
            sha_v3 = "3" * 40
            current_remote = {"sha": sha_v1, "msg": "initial release"}

            def fake_fetch(url: str) -> dict:
                if "/git/trees/" in url:
                    return {
                        "tree": [
                            {
                                "type": "blob",
                                "path": "fizz_win/__init__.py",
                                "sha": _git_blob_sha(init_file.read_bytes()),
                            },
                            {
                                "type": "blob",
                                "path": "fizz_win/effects/community/my_fx.py",
                                "sha": _git_blob_sha(user_fx.read_bytes()),
                            },
                        ]
                    }
                return {
                    "sha": current_remote["sha"],
                    "html_url": "https://github.com/armup31/fizz-rgb-windows",
                    "commit": {
                        "message": current_remote["msg"],
                        "committer": {"date": "2026-12-04T12:00:00Z"},
                        "tree": {"sha": "tree123"},
                    },
                }

            def fake_download(_url: str, dest: Path) -> None:
                with zipfile.ZipFile(dest, "w") as zf:
                    zf.writestr("fizz-rgb-windows-main/fizz_win/__init__.py", '__version__ = "1.1.0"\n')
                    zf.writestr("fizz-rgb-windows-main/launcher.pyw", "# updated launcher\n")

            updater = GitHubUpdater(app_dir=app_dir, fetch_json=fake_fetch, download_file=fake_download)

            # First check matches local tree -> up to date and writes commit marker
            st1 = updater.check()
            self.assertFalse(st1["available"])
            self.assertEqual((app_dir / COMMIT_MARKER_FILE).read_text(encoding="utf-8").strip(), sha_v1)

            # New remote commit arrives -> available and not dismissed
            current_remote["sha"] = sha_v2
            current_remote["msg"] = "feat: add smooth update flow"
            store = ProfileStore(Path(td) / "profiles.json")
            settings = SettingsStore(Path(td) / "settings.json")
            daemon = FizzDaemon(
                transport=MockHidTransport(),
                profile_store=store,
                settings_store=settings,
                updater=updater,
            )
            restarted = []
            daemon.set_restart_callback(lambda: restarted.append(True))
            daemon.start()
            server = build_http_server(daemon, host="127.0.0.1", port=0)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/update/check", data=b"{}", method="POST")
                with urllib.request.urlopen(req) as r:
                    u = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(u["available"])
                    self.assertFalse(u["dismissed"])
                    self.assertEqual(u["remoteSha"], sha_v2[:7])

                # Dismissing popup marks it dismissed (moves to Settings) and persists
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/update/dismiss", data=b"{}", method="POST")
                with urllib.request.urlopen(req) as r:
                    u = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(u["available"])
                    self.assertTrue(u["dismissed"])

                # A newer commit resets dismissed so the popup appears again
                current_remote["sha"] = sha_v3
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/update/check", data=b"{}", method="POST")
                with urllib.request.urlopen(req) as r:
                    u = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(u["available"])
                    self.assertFalse(u["dismissed"])

                # Applying update replaces app files, keeps community effects, triggers restart
                req = urllib.request.Request(f"http://127.0.0.1:{port}/api/update/apply", data=b"{}", method="POST")
                with urllib.request.urlopen(req) as r:
                    res = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(res["ok"])
                    self.assertTrue(res["restarting"])
                time.sleep(0.05)
                self.assertEqual(len(restarted), 1)
                self.assertIn("1.1.0", init_file.read_text(encoding="utf-8"))
                self.assertTrue(user_fx.exists())
                self.assertEqual((app_dir / COMMIT_MARKER_FILE).read_text(encoding="utf-8").strip(), sha_v3)
            finally:
                server.shutdown()
                server.server_close()
                daemon.stop()

    def test_updater_skips_identical_and_defers_locked_files(self) -> None:
        from unittest import mock
        import shutil as _shutil

        with tempfile.TemporaryDirectory() as td:
            app_dir = Path(td) / "app"
            (app_dir / "fizz_win").mkdir(parents=True)
            init_file = app_dir / "fizz_win" / "__init__.py"
            init_file.write_text('__version__ = "1.0.0"\n', encoding="utf-8")
            launcher_file = app_dir / "launcher.pyw"
            launcher_file.write_text("# same\n", encoding="utf-8")
            font_file = app_dir / "fizz_win" / "locked.ttf"
            font_file.write_bytes(b"OLD_FONT")

            sha_new = "4" * 40

            def fake_fetch(_url: str) -> dict:
                return {"sha": sha_new, "commit": {"message": "font update", "committer": {}, "tree": {}}}

            def fake_download(_url: str, dest: Path) -> None:
                with zipfile.ZipFile(dest, "w") as zf:
                    zf.writestr("fizz-rgb-windows-main/fizz_win/__init__.py", '__version__ = "1.0.0"\n')
                    zf.writestr("fizz-rgb-windows-main/launcher.pyw", "# same\n")
                    zf.writestr("fizz-rgb-windows-main/fizz_win/locked.ttf", b"NEW_FONT")

            updater = GitHubUpdater(app_dir=app_dir, fetch_json=fake_fetch, download_file=fake_download)
            real_copy2 = _shutil.copy2

            def selective_copy2(src, dst, *args, **kwargs):
                if Path(dst).resolve() == font_file.resolve():
                    raise PermissionError(32, "being used by another process")
                return real_copy2(src, dst, *args, **kwargs)

            with mock.patch("fizz_win.updater.shutil.copy2", side_effect=selective_copy2):
                res = updater.apply()

            self.assertTrue(res["ok"])
            # Marker must stay unwritten until the deferred file is copied after exit
            self.assertFalse((app_dir / COMMIT_MARKER_FILE).exists())
            pending = updater.consume_pending_apply()
            self.assertIsNotNone(pending)
            pending_dir, deferred, marker_path = pending
            self.assertEqual(len(deferred), 1)
            self.assertEqual(Path(deferred[0][1]).resolve(), font_file.resolve())
            self.assertEqual(Path(marker_path).resolve(), (app_dir / COMMIT_MARKER_FILE).resolve())
            self.assertEqual(Path(deferred[0][0]).read_bytes(), b"NEW_FONT")
            _shutil.rmtree(pending_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
