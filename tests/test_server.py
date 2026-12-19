import json
import socket
import socketserver
import threading
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import server
from server import ConsoleState, VK, key_events_for


class PowerPointMappingTests(unittest.TestCase):
    def test_next_and_previous_use_arrow_keys(self):
        self.assertEqual(key_events_for("next"), [(VK["RIGHT"], False), (VK["RIGHT"], True)])
        self.assertEqual(key_events_for("previous"), [(VK["LEFT"], False), (VK["LEFT"], True)])

    def test_laser_uses_pointer_toggle_shortcuts(self):
        self.assertEqual(key_events_for("laser", laser_active=False), [(VK["CTRL"], False), (VK["L"], False), (VK["L"], True), (VK["CTRL"], True)])
        self.assertEqual(key_events_for("laser", laser_active=True), [(VK["CTRL"], False), (VK["A"], False), (VK["A"], True), (VK["CTRL"], True)])

    def test_goto_types_slide_number_and_enters(self):
        self.assertEqual(key_events_for("goto", slide=12), [
            (0x31, False), (0x31, True), (0x32, False), (0x32, True),
            (VK["ENTER"], False), (VK["ENTER"], True),
        ])


class ConsoleStateTests(unittest.TestCase):
    def setUp(self):
        self.state = ConsoleState()

    def test_pair_code_creates_session_and_updates_connection(self):
        token = self.state.pair(self.state.pair_code, "127.0.0.1")
        self.assertTrue(self.state.valid_token(token))
        self.assertTrue(self.state.snapshot()["phoneConnected"])

    def test_selected_deck_navigation_and_page_bounds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            images = []
            for index in range(1, 3):
                image = root / f"slide-{index}.png"
                image.write_bytes(b"png")
                images.append(image)
            self.state.load_deck("demo.pptx", "deck1", root, images, ["首页", "结尾"])
            self.state.dispatch("next")
            self.assertEqual(self.state.snapshot()["slide"], 2)
            self.state.dispatch("goto", 1)
            self.assertEqual(self.state.snapshot()["slide"], 1)
            self.state.dispatch("previous")
            self.assertEqual(self.state.snapshot()["slide"], 1)
            with self.assertRaises(ValueError):
                self.state.dispatch("goto", 3)

    def test_laser_position_and_whiteboard_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "slide-1.png"; image.write_bytes(b"png")
            self.state.load_deck("demo.pptx", "deck1", root, [image], ["首页"])
            self.state.dispatch("laser")
            self.state.dispatch("laser_move", {"x": 18.5, "y": 72.25})
            state = self.state.snapshot()
            self.assertAlmostEqual(state["laserX"], 18.5)
            self.assertAlmostEqual(state["laserY"], 72.25)
            with patch.object(server, "WHITEBOARD_FILE", root / "whiteboard.txt"):
                self.state.dispatch("whiteboard_set", "作业：完成第 3 章练习题")
                self.assertEqual((root / "whiteboard.txt").read_text(encoding="utf-8"), "作业：完成第 3 章练习题")
            self.assertEqual(self.state.snapshot()["whiteboardText"], "作业：完成第 3 章练习题")

    def test_toggles_and_timer(self):
        self.state.dispatch("black")
        self.assertTrue(self.state.snapshot()["black"])
        self.state.dispatch("laser")
        self.assertTrue(self.state.snapshot()["laser"])
        self.state.dispatch("timer_toggle")
        self.assertTrue(self.state.snapshot()["timerRunning"])
        self.state.dispatch("timer_toggle")
        self.assertFalse(self.state.snapshot()["timerRunning"])

    def test_deck_navigation_uses_selected_slides(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            images = []
            for index in range(1, 3):
                image = root / f"slide-{index}.png"
                image.write_bytes(b"png")
                images.append(image)
            self.state.load_deck("demo.pptx", "deck1", root, images, ["首页", "结尾"])
            self.state.dispatch("next")
            self.assertEqual(self.state.snapshot()["slide"], 2)
            self.state.dispatch("previous")
            self.assertEqual(self.state.snapshot()["slide"], 1)

    def test_control_requires_selected_deck(self):
        with self.assertRaisesRegex(RuntimeError, "选择并上传 PPT"):
            self.state.dispatch("next")

    def test_unknown_command_rejected(self):
        with self.assertRaises(ValueError):
            self.state.dispatch("execute-shell")


class LanDiscoveryTests(unittest.TestCase):
    def test_udp_discovery_returns_http_port(self):
        udp = socketserver.ThreadingUDPServer(("127.0.0.1", 0), server.DiscoveryHandler)
        thread = threading.Thread(target=udp.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.settimeout(2)
                client.sendto(server.DISCOVERY_REQUEST, udp.server_address)
                payload, _ = client.recvfrom(1024)
            self.assertEqual(json.loads(payload), {"service": "stagecue", "port": server.PORT})
        finally:
            udp.shutdown()
            udp.server_close()
            thread.join(timeout=2)


class HttpApiTests(unittest.TestCase):
    def setUp(self):
        self.original_state = server.STATE
        server.STATE = ConsoleState()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        server.STATE = self.original_state

    def request(self, path, *, data=None, token=None):
        body = None if data is None else json.dumps(data).encode("utf-8")
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["X-StageCue-Token"] = token
        req = urllib.request.Request(self.base + path, data=body, headers=headers)
        return urllib.request.urlopen(req, timeout=3)

    def test_desktop_and_phone_pages_are_served(self):
        with self.request("/") as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"StageCue", response.read())
        with self.request("/remote") as response:
            self.assertEqual(response.status, 200)
            self.assertIn("utf-8", response.headers.get("Content-Type", "").lower())

    def test_pair_then_control_requires_uploaded_deck(self):
        with self.request("/api/pair", data={"code": server.STATE.pair_code}) as response:
            paired = json.loads(response.read())
        token = paired["token"]
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/control", data={"token": token, "action": "next"})
        self.assertEqual(error.exception.code, 409)

    def test_unpaired_device_cannot_control(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/control", data={"token": "invalid", "action": "next"})
        self.assertEqual(error.exception.code, 401)

    def test_phone_cannot_change_host_mode(self):
        with self.request("/api/pair", data={"code": server.STATE.pair_code}) as response:
            token = json.loads(response.read())["token"]
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/control", data={"token": token, "action": "set_mode", "value": "ppt"})
        self.assertEqual(error.exception.code, 403)


if __name__ == "__main__":
    unittest.main()


