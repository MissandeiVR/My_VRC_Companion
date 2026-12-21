import json
import os
import threading
from pythonosc import dispatcher, osc_server, udp_client
from paths import get_active_config_path


def _load_osc_ports():
    send_port = 9010
    recv_port = 9011
    cfg_path = get_active_config_path()
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            send_port = int(cfg.get("osc_send_port", 9010))
            recv_port = int(cfg.get("osc_recv_port", 9011))
        except Exception:
            pass
    return send_port, recv_port


OSC_IN_PORT, OSC_OUT_PORT = _load_osc_ports()
_client = udp_client.SimpleUDPClient("127.0.0.1", OSC_IN_PORT)

_disp = dispatcher.Dispatcher()
_default_handlers = []
_server_started = False
_server_lock = threading.Lock()


def _route_default(address, *args):
    for handler in list(_default_handlers):
        try:
            handler(address, *args)
        except Exception as e:
            print(f"[osc.py] Handler error on {address}: {e}", flush=True)


_disp.set_default_handler(_route_default)


def send_message(address, value):
    _client.send_message(address, value)


def send_param(param_name, value):
    addr = param_name if param_name.startswith("/") else f"/avatar/parameters/{param_name}"
    _client.send_message(addr, value)


def send_input(input_name, value):
    addr = input_name if input_name.startswith("/") else f"/input/{input_name}"
    _client.send_message(addr, value)


def send_chatbox(text, send_immediately=True):
    _client.send_message("/chatbox/input", [str(text), bool(send_immediately)])


def subscribe(address, callback):
    """Register a callback for a specific OSC address (or '*' for all unhandled params)."""
    if address == "*":
        if callback not in _default_handlers:
            _default_handlers.append(callback)
    else:
        _disp.map(address, callback)


def start_server(port=None):
    """Start the shared OSC listener once (safe to call from multiple modules)."""
    global _server_started
    with _server_lock:
        if _server_started:
            return
        _server_started = True

    listen_port = int(port) if port is not None else OSC_OUT_PORT

    def _serve():
        try:
            srv = osc_server.ThreadingOSCUDPServer(("127.0.0.1", listen_port), _disp)
            srv.serve_forever()
        except OSError as e:
            print(f"[osc.py] OSC listener port {listen_port} busy or unavailable: {e}", flush=True)

    threading.Thread(target=_serve, daemon=True).start()
