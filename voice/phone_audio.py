"""Authenticated phone-microphone relay for ADA.

The dashboard authenticates the LAN client; this receiver accepts only the
loopback relay from dashboard.py. Audio is mono float32 LE, 16 kHz, 40 ms/frame.
"""
from __future__ import annotations

import queue
import socket
import threading

HOST = "127.0.0.1"
PORT = 8767
FRAME_BYTES = 640 * 4
_frames: queue.Queue[bytes] = queue.Queue(maxsize=32)
_active = threading.Event()
_stop = threading.Event()
_server: socket.socket | None = None


def _client_loop(conn: socket.socket) -> None:
    _active.set()
    try:
        conn.settimeout(2.0)
        pending = bytearray()
        while not _stop.is_set():
            try:
                chunk = conn.recv(8192)
            except socket.timeout:
                continue
            if not chunk:
                break
            pending.extend(chunk)
            while len(pending) >= FRAME_BYTES:
                frame = bytes(pending[:FRAME_BYTES])
                del pending[:FRAME_BYTES]
                try:
                    _frames.put_nowait(frame)
                except queue.Full:
                    try:
                        _frames.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        _frames.put_nowait(frame)
                    except queue.Full:
                        pass
    except OSError:
        pass
    finally:
        _active.clear()
        while True:
            try:
                _frames.get_nowait()
            except queue.Empty:
                break
        try:
            conn.close()
        except OSError:
            pass


def _serve() -> None:
    global _server
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(1)
    server.settimeout(1.0)
    _server = server
    try:
        while not _stop.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            _client_loop(conn)
    finally:
        try:
            server.close()
        except OSError:
            pass
        _server = None


def start_server() -> None:
    if getattr(start_server, "_started", False):
        return
    start_server._started = True
    threading.Thread(target=_serve, name="ada-phone-audio", daemon=True).start()


def is_active() -> bool:
    return _active.is_set()


def read_frame(timeout: float = 0.05) -> bytes | None:
    try:
        return _frames.get(timeout=timeout)
    except queue.Empty:
        return None


def stop_server() -> None:
    _stop.set()
    server = _server
    if server is not None:
        try:
            server.close()
        except OSError:
            pass
