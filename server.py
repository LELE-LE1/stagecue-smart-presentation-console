from __future__ import annotations

import ctypes
import cgi
import mimetypes
import shutil
import ipaddress
import json
import secrets
import socketserver
import socket
import sys
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
HOST = "0.0.0.0"
PORT = 8765
DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"STAGECUE_DISCOVER"
MAX_BODY = 4096
MAX_UPLOAD = 120 * 1024 * 1024
WHITEBOARD_FILE = ROOT / "whiteboard.txt"
UPLOADS = ROOT / "uploads"
PAIR_WINDOW_SECONDS = 60
PAIR_MAX_ATTEMPTS = 8

SLIDE_TITLES = [
    "网络与协议分层", "应用层服务", "DNS 名称解析", "HTTP 请求与响应",
    "套接字编程", "TCP 可靠传输", "TCP 三次握手", "TCP 流量控制",
    "拥塞控制", "UDP 数据报", "端口与多路复用", "TCP 三次握手",
    "可靠传输与确认机制", "滑动窗口", "丢包与重传", "TLS 安全连接",
    "HTTPS 工作流程", "局域网寻址", "ARP 地址解析", "IP 路由",
    "子网划分", "网络抓包", "并发服务器", "多线程通信",
    "实时消息推送", "局域网应用", "性能测试", "总结与展望",
]

VK = {
    "CTRL": 0x11, "L": 0x4C, "A": 0x41, "RIGHT": 0x27, "LEFT": 0x25,
    "ESC": 0x1B, "ENTER": 0x0D, "F5": 0x74, "B": 0x42,
}


def key_events_for(action: str, *, laser_active: bool = False, slide: int = 1) -> list[tuple[int, bool]]:
    """Return (virtual-key, key-up) events; kept separate so mapping can be tested without sending keys."""
    def tap(key: int) -> list[tuple[int, bool]]:
        return [(key, False), (key, True)]

    if action == "next":
        return tap(VK["RIGHT"])
    if action == "previous":
        return tap(VK["LEFT"])
    if action == "black":
        return tap(VK["B"])
    if action == "start":
        return tap(VK["F5"])
    if action == "end":
        return tap(VK["ESC"])
    if action == "laser":
        key = VK["A"] if laser_active else VK["L"]
        return [(VK["CTRL"], False), (key, False), (key, True), (VK["CTRL"], True)]
    if action == "goto":
        digits = str(slide)
        events: list[tuple[int, bool]] = []
        for digit in digits:
            events.extend(tap(0x30 + int(digit)))
        events.extend(tap(VK["ENTER"]))
        return events
    raise ValueError(f"Unsupported PowerPoint action: {action}")


def _foreground_is_powerpoint() -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not process:
        return False
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = ctypes.c_ulong(len(path))
        ok = kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
        return bool(ok and Path(path.value).name.lower() == "powerpnt.exe")
    finally:
        kernel32.CloseHandle(process)


def control_powerpoint_slideshow(action: str, slide: int | None = None) -> None:
    """Control an active PowerPoint slide show in an isolated COM apartment."""
    if sys.platform != "win32":
        raise RuntimeError("PowerPoint 实际控制目前仅支持 Windows。")

    result: dict[str, Exception] = {}

    def run_com_action() -> None:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            try:
                app = win32com.client.GetActiveObject("PowerPoint.Application")
            except Exception as exc:
                raise RuntimeError("未检测到正在运行的 PowerPoint，请先打开演示文稿并开始放映。") from exc
            try:
                shows = app.SlideShowWindows
                if shows.Count < 1:
                    raise RuntimeError("PowerPoint 尚未进入幻灯片放映，请先在电脑上开始放映。")
                view = shows.Item(1).View
                if action == "next":
                    view.Next()
                elif action == "previous":
                    view.Previous()
                elif action == "goto":
                    view.GotoSlide(int(slide))
                else:
                    raise ValueError(f"不支持的 PowerPoint 放映操作：{action}")
            except RuntimeError:
                raise
            except Exception as exc:
                raise RuntimeError("PowerPoint 放映控制失败，请确认放映窗口仍在运行。") from exc
        except Exception as exc:
            result["error"] = exc
        finally:
            pythoncom.CoUninitialize()

    worker = threading.Thread(target=run_com_action, name="stagecue-powerpoint-com", daemon=True)
    worker.start()
    worker.join(timeout=10)
    if worker.is_alive():
        raise RuntimeError("PowerPoint 响应超时，请确认放映窗口仍在运行。")
    if "error" in result:
        error = result["error"]
        if isinstance(error, RuntimeError):
            raise error
        raise RuntimeError("PowerPoint 放映控制失败，请确认放映窗口仍在运行。") from error

def send_powerpoint_keys(events: list[tuple[int, bool]]) -> None:
    if sys.platform != "win32":
        raise RuntimeError("真实 PowerPoint 控制目前仅支持 Windows。")
    if not _foreground_is_powerpoint():
        raise RuntimeError("没有检测到前台 PowerPoint 窗口。请先在电脑上打开并激活放映窗口。")

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_ulong), ("u", INPUTUNION)]

    events_array = (INPUT * len(events))()
    for index, (key, is_key_up) in enumerate(events):
        flags = 0x0002 if is_key_up else 0
        events_array[index] = INPUT(1, INPUTUNION(ki=KEYBDINPUT(key, 0, flags, 0, 0)))
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = ctypes.c_uint
    sent = user32.SendInput(len(events_array), events_array, ctypes.sizeof(INPUT))
    if sent != len(events_array):
        raise RuntimeError("PowerPoint 未接收完整按键，请确认放映窗口仍处于前台。")


def render_presentation_file(source: Path, output_dir: Path) -> tuple[list[Path], list[str]]:
    """Render a selected PowerPoint file into browser-friendly PNGs."""
    if sys.platform != "win32":
        raise RuntimeError("选择 PPT 文件需要 Windows PowerPoint。")

    result: dict[str, object] = {}

    def worker() -> None:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        app = None
        presentation = None
        try:
            app = win32com.client.DispatchEx("PowerPoint.Application")
            app.Visible = True
            presentation = app.Presentations.Open(str(source), ReadOnly=True, Untitled=False, WithWindow=False)
            total = int(presentation.Slides.Count)
            if total <= 0:
                raise RuntimeError("这个演示文稿没有可展示的幻灯片。")
            output_dir.mkdir(parents=True, exist_ok=True)
            images: list[Path] = []
            titles: list[str] = []
            for index in range(1, total + 1):
                slide = presentation.Slides.Item(index)
                image = output_dir / f"slide-{index:04d}.png"
                slide.Export(str(image), "PNG", 1600, 900)
                images.append(image)
                title = f"第 {index} 张"
                try:
                    shape = slide.Shapes.Title
                    value = str(shape.TextFrame.TextRange.Text).replace("\\r", " ").replace("\\n", " ").strip()
                    if value:
                        title = value[:80]
                except Exception:
                    pass
                titles.append(title)
            result["images"] = images
            result["titles"] = titles
        except RuntimeError as exc:
            result["error"] = exc
        except Exception as exc:
            result["error"] = RuntimeError("PPT 渲染失败，请确认文件可正常打开且 PowerPoint 已安装。")
            result["cause"] = exc
        finally:
            try:
                if presentation is not None:
                    presentation.Close()
            except Exception:
                pass
            try:
                if app is not None:
                    app.Quit()
            except Exception:
                pass
            pythoncom.CoUninitialize()

    thread = threading.Thread(target=worker, name="stagecue-render-ppt", daemon=True)
    thread.start()
    thread.join(timeout=120)
    if thread.is_alive():
        raise RuntimeError("PPT 渲染超时，请检查文件大小或 PowerPoint 状态。")
    if "error" in result:
        raise result["error"]  # type: ignore[misc]
    return result["images"], result["titles"]  # type: ignore[return-value]

def discovery_response() -> bytes:
    return json.dumps({"service": "stagecue", "port": PORT}).encode("utf-8")


class DiscoveryHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        data, sock = self.request
        if data.strip() == DISCOVERY_REQUEST:
            sock.sendto(discovery_response(), self.client_address)


def local_addresses() -> list[str]:
    addresses: set[str] = set()

    def add_if_usable(address: str) -> None:
        ip = ipaddress.ip_address(address)
        if not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast):
            addresses.add(address)

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM):
            add_if_usable(info[4][0])
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))
            add_if_usable(probe.getsockname()[0])
    except OSError:
        pass
    # Prefer globally addressed WLAN/campus interfaces, then list private LAN/VPN routes.
    return sorted(addresses, key=lambda value: (not ipaddress.ip_address(value).is_global, value))


class ConsoleState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.pair_code = f"{secrets.randbelow(1_000_000):06d}"
        self.host_token = secrets.token_urlsafe(24)
        self.addresses = local_addresses()
        self.sessions: dict[str, dict[str, float | str]] = {}
        self.pair_attempts: dict[str, deque[float]] = defaultdict(deque)
        self.mode = "deck"
        self.deck_id = ""
        self.deck_name = "尚未选择演示文稿"
        self.deck_dir: Path | None = None
        self.deck_images: list[Path] = []
        self.deck_titles: list[str] = []
        self.slide = 1
        self.total = 0
        self.active = False
        self.black = False
        self.laser = False
        self.laser_x = 50.0
        self.laser_y = 50.0
        self.whiteboard_visible = False
        try:
            self.whiteboard_text = WHITEBOARD_FILE.read_text(encoding="utf-8")[:8000] if WHITEBOARD_FILE.is_file() else ""
        except OSError:
            self.whiteboard_text = ""
        self.notes_visible = False
        self.timer_running = False
        self.timer_elapsed = 0.0
        self.timer_started = 0.0
        self.events: deque[dict[str, str]] = deque(maxlen=12)
        self._log("控制台已启动", "系统")

    def _log(self, message: str, kind: str = "操作") -> None:
        self.events.appendleft({"time": datetime.now().strftime("%H:%M:%S"), "message": message, "kind": kind})

    def valid_token(self, token: str) -> bool:
        return token == self.host_token or token in self.sessions

    def pair(self, code: str, client_ip: str) -> str:
        now = time.monotonic()
        attempts = self.pair_attempts[client_ip]
        while attempts and now - attempts[0] > PAIR_WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= PAIR_MAX_ATTEMPTS:
            raise PermissionError("尝试次数过多，请稍后再试。")
        attempts.append(now)
        if not secrets.compare_digest(code, self.pair_code):
            raise PermissionError("配对码不正确，请检查电脑端显示的 6 位数字。")
        token = secrets.token_urlsafe(24)
        with self.lock:
            self.sessions[token] = {"last_seen": now, "name": "手机遥控器"}
            self._log("手机设备已配对", "连接")
        return token

    def load_deck(self, name: str, deck_id: str, deck_dir: Path, images: list[Path], titles: list[str]) -> None:
        with self.lock:
            self.deck_name = name
            self.deck_id = deck_id
            self.deck_dir = deck_dir
            self.deck_images = images
            self.deck_titles = titles
            self.total = len(images)
            self.slide = 1
            self.active = False
            self.black = False
            self.laser = False
            self.laser_x = 50.0
            self.laser_y = 50.0
            self.whiteboard_visible = False
            self.notes_visible = False
            self.mode = "deck"
            self._log(f"已加载演示文稿：{name}", "文件")

    def slide_image(self, deck_id: str, slide: int) -> Path | None:
        with self.lock:
            if deck_id != self.deck_id or slide < 1 or slide > len(self.deck_images):
                return None
            image = self.deck_images[slide - 1]
            return image if image.is_file() else None

    def snapshot(self) -> dict:
        with self.lock:
            elapsed = self.timer_elapsed
            if self.timer_running:
                elapsed += max(0.0, time.monotonic() - self.timer_started)
            now = time.monotonic()
            connected = any(now - float(session["last_seen"]) < 8 for session in self.sessions.values())
            current_title = self.deck_titles[self.slide - 1] if self.deck_titles and self.slide <= len(self.deck_titles) else "请选择演示文稿"
            next_title = self.deck_titles[self.slide] if self.deck_titles and self.slide < self.total else "演示结束"
            return {
                "mode": self.mode,
                "deckId": self.deck_id,
                "deckName": self.deck_name,
                "hasDeck": bool(self.deck_images),
                "slide": self.slide,
                "total": self.total,
                "title": current_title,
                "nextTitle": next_title,
                "active": self.active,
                "black": self.black,
                "laser": self.laser,
                "laserX": self.laser_x,
                "laserY": self.laser_y,
                "whiteboardVisible": self.whiteboard_visible,
                "whiteboardText": self.whiteboard_text,
                "notesVisible": self.whiteboard_visible,
                "timerRunning": self.timer_running,
                "timerSeconds": int(elapsed),
                "phoneConnected": connected,
                "pairedCount": len(self.sessions),
                "events": list(self.events),
                "updatedAt": datetime.now().strftime("%H:%M:%S"),
            }

    def touch(self, token: str) -> None:
        with self.lock:
            if token in self.sessions:
                self.sessions[token]["last_seen"] = time.monotonic()

    def dispatch(self, action: str, value=None) -> dict:
        with self.lock:
            if action == "set_mode":
                if value not in ("deck", "demo", "ppt"):
                    raise ValueError("控制模式无效。")
                self.mode = "deck" if value in ("deck", "demo") else value
                self._log("使用已选演示文稿控制模式", "模式")
                return self.snapshot()

            if action == "next":
                if not self.deck_images:
                    raise RuntimeError("请先在电脑网页选择并上传 PPT。")
                if self.slide < self.total:
                    self.slide += 1
                self._log("翻到下一页")
            elif action == "previous":
                if not self.deck_images:
                    raise RuntimeError("请先在电脑网页选择并上传 PPT。")
                if self.slide > 1:
                    self.slide -= 1
                self._log("返回上一页")
            elif action == "goto":
                target = int(value)
                if not 1 <= target <= self.total:
                    raise ValueError(f"页码必须在 1 到 {self.total} 之间。")
                if not self.deck_images:
                    raise RuntimeError("请先在电脑网页选择并上传 PPT。")
                self.slide = target
                self._log(f"跳转到第 {target} 页")
            elif action == "black":
                self.black = not self.black
                self._log("已切换黑屏" if self.black else "已恢复幻灯片")
            elif action == "laser":
                self.laser = not self.laser
                self._log("已开启激光指示" if self.laser else "已关闭激光指示")
            elif action == "start":
                self.active = True
                self.black = False
                self._log("开始放映", "放映")
            elif action == "end":
                self.active = False
                self.black = False
                self.laser = False
                self._log("结束放映", "放映")
            elif action == "timer_toggle":
                if self.timer_running:
                    self.timer_elapsed += max(0.0, time.monotonic() - self.timer_started)
                    self.timer_running = False
                    self._log("演讲计时已暂停", "计时")
                else:
                    self.timer_started = time.monotonic()
                    self.timer_running = True
                    self._log("演讲计时已开始", "计时")
            elif action == "timer_reset":
                self.timer_elapsed = 0.0
                self.timer_started = time.monotonic() if self.timer_running else 0.0
                self._log("演讲计时已归零", "计时")
            elif action in {"notes_toggle", "whiteboard_toggle"}:
                self.whiteboard_visible = not self.whiteboard_visible
                self.notes_visible = self.whiteboard_visible
                self._log("白板已打开" if self.whiteboard_visible else "白板已隐藏")
            elif action == "whiteboard_set":
                text = str(value or "")[:8000]
                self.whiteboard_text = text
                try:
                    WHITEBOARD_FILE.write_text(text, encoding="utf-8")
                except OSError as exc:
                    raise RuntimeError("白板保存失败，请检查文件权限。") from exc
                self.whiteboard_visible = True
                self.notes_visible = True
                self._log("白板内容已保存", "白板")
            elif action == "laser_move":
                if not self.deck_images:
                    raise RuntimeError("请先在电脑网页选择并上传 PPT。")
                if not isinstance(value, dict):
                    raise ValueError("激光笔位置格式无效。")
                try:
                    x = float(value.get("x", 50))
                    y = float(value.get("y", 50))
                except (TypeError, ValueError) as exc:
                    raise ValueError("激光笔位置格式无效。") from exc
                self.laser_x = max(0.0, min(100.0, x))
                self.laser_y = max(0.0, min(100.0, y))
            elif action == "unpair":
                self.sessions.clear()
                self._log("已断开所有手机设备", "连接")
            else:
                raise ValueError("不支持的操作。")
            return self.snapshot()


STATE = ConsoleState()


class Handler(BaseHTTPRequestHandler):
    server_version = "StageCue/0.1"

    def log_message(self, fmt, *args):
        # Never include query strings or request bodies in logs; they may carry session credentials.
        path = urlparse(self.path).path
        print(f"[{self.log_date_time_string()}] {self.address_string()} {self.command} {path}")

    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            raise ValueError("请求内容为空或超出限制。")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("请求格式无效。")
        return data

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/api/state":
            token = self.headers.get("X-StageCue-Token", "")
            if not STATE.valid_token(token):
                return self._json(401, {"error": "设备尚未配对。"})
            STATE.touch(token)
            return self._json(200, {"state": STATE.snapshot()})
        if parsed.path in ("/", "/index.html"):
            token = STATE.host_token
            html = (PUBLIC / "host.html").read_text(encoding="utf-8")
            html = html.replace("__HOST_TOKEN__", token)
            html = html.replace("__PAIR_CODE__", STATE.pair_code)
            html = html.replace("__PHONE_URLS__", json.dumps([f"http://{ip}:{PORT}/remote" for ip in STATE.addresses], ensure_ascii=False))
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if parsed.path == "/remote":
            return self._file("remote.html", "text/html; charset=utf-8")
        if parsed.path == "/styles.css":
            return self._file("styles.css", "text/css; charset=utf-8")
        if parsed.path == "/host.js":
            return self._file("host.js", "text/javascript; charset=utf-8")
        if parsed.path == "/remote.js":
            return self._file("remote.js", "text/javascript; charset=utf-8")
        if parsed.path == "/api/slide-image":
            token = query.get("token", [""])[0]
            if not STATE.valid_token(token):
                return self._json(401, {"error": "设备尚未配对。"})
            try:
                slide = int(query.get("slide", ["0"])[0])
            except ValueError:
                slide = 0
            image = STATE.slide_image(query.get("deck", [""])[0], slide)
            if image is None:
                return self._json(404, {"error": "幻灯片图片不存在。"})
            return self._send(200, image.read_bytes(), "image/png")
        if parsed.path == "/api/health":
            return self._json(200, {"ok": True, "service": "StageCue"})
        return self._json(404, {"error": "找不到此页面。"})

    def _file(self, name: str, content_type: str):
        path = PUBLIC / name
        if not path.is_file():
            return self._json(404, {"error": "页面资源不存在。"})
        return self._send(200, path.read_bytes(), content_type)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/upload":
                token = self.headers.get("X-StageCue-Token", "")
                if token != STATE.host_token:
                    return self._json(403, {"error": "仅电脑控制台可上传演示文稿。"})
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_UPLOAD:
                    return self._json(413, {"error": "文件为空或超过 120 MB。"})
                content_type = self.headers.get("Content-Type", "")
                if "multipart/form-data" not in content_type:
                    return self._json(400, {"error": "上传格式无效。"})
                form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": content_type})
                field = form["presentation"] if "presentation" in form else None
                filename = Path(getattr(field, "filename", "") or "").name
                if field is None or not filename:
                    return self._json(400, {"error": "请选择 .ppt 或 .pptx 文件。"})
                if Path(filename).suffix.lower() not in {".ppt", ".pptx"}:
                    return self._json(400, {"error": "只支持 .ppt 和 .pptx 文件。"})
                UPLOADS.mkdir(parents=True, exist_ok=True)
                deck_id = secrets.token_urlsafe(10)
                deck_dir = UPLOADS / deck_id
                deck_dir.mkdir(parents=True, exist_ok=True)
                source = deck_dir / filename
                with source.open("wb") as output:
                    shutil.copyfileobj(field.file, output)
                images, titles = render_presentation_file(source, deck_dir / "slides")
                STATE.load_deck(filename, deck_id, deck_dir / "slides", images, titles)
                return self._json(200, {"state": STATE.snapshot()})
            data = self._body()
            if parsed.path == "/api/pair":
                try:
                    token = STATE.pair(str(data.get("code", "")), self.client_address[0])
                except PermissionError as exc:
                    return self._json(429 if "次数过多" in str(exc) else 403, {"error": str(exc)})
                return self._json(200, {"token": token, "state": STATE.snapshot()})

            token = str(data.get("token", ""))
            if not STATE.valid_token(token):
                return self._json(401, {"error": "设备尚未配对，请先输入电脑端配对码。"})
            if token in STATE.sessions:
                STATE.touch(token)

            if parsed.path == "/api/control":
                action = str(data.get("action", ""))
                if action in {"set_mode", "unpair"} and token != STATE.host_token:
                    return self._json(403, {"error": "此操作仅允许电脑控制台执行。"})
                state = STATE.dispatch(action, data.get("value"))
                return self._json(200, {"state": state})
            if parsed.path == "/api/host-info":
                if token != STATE.host_token:
                    return self._json(403, {"error": "仅电脑控制台可查看连接信息。"})
                return self._json(200, {
                    "pairCode": STATE.pair_code,
                    "phoneUrls": [f"http://{ip}:{PORT}/remote" for ip in STATE.addresses],
                    "state": STATE.snapshot(),
                })
            return self._json(404, {"error": "找不到此接口。"})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self._json(400, {"error": str(exc) or "请求数据无效。"})
        except RuntimeError as exc:
            return self._json(409, {"error": str(exc)})
        except Exception as exc:
            print(f"API error: {exc}")
            return self._json(500, {"error": "控制台内部错误，请查看电脑端窗口。"})


def main() -> None:
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    httpd.daemon_threads = True
    discovery = socketserver.ThreadingUDPServer((HOST, DISCOVERY_PORT), DiscoveryHandler)
    discovery.daemon_threads = True
    threading.Thread(target=discovery.serve_forever, name="stagecue-discovery", daemon=True).start()
    print("\nStageCue 智能演讲控制台已启动")
    print(f"电脑控制台：http://127.0.0.1:{PORT}/")
    if STATE.addresses:
        print("手机端地址（同一 Wi-Fi）：")
        for ip in STATE.addresses:
            print(f"  http://{ip}:{PORT}/remote")
    else:
        print("未检测到局域网 IP；请确认电脑已连接 Wi-Fi。")
    print(f"手机配对码：{STATE.pair_code}")
    print("按 Ctrl+C 结束服务。\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStageCue 已停止。")
    finally:
        httpd.server_close()
        discovery.shutdown()
        discovery.server_close()


if __name__ == "__main__":
    main()


