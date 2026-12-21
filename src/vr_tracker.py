import osc

_vr_active = False

def _on_vr_param(address, *args):
    global _vr_active
    if args:
        _vr_active = bool(args[0])

def init_vr_tracker():
    osc.subscribe("/avatar/parameters/VRMode", _on_vr_param)
    osc.start_server()

def is_in_vr():
    return _vr_active
