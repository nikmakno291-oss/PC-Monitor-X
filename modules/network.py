import psutil
import time

_previous = None
_previous_time = None

def get_network_info():
    global _previous, _previous_time
    counters = psutil.net_io_counters()
    now = time.monotonic()
    download = upload = 0.0

    if _previous is not None and _previous_time is not None:
        elapsed = max(now - _previous_time, 0.001)
        download = max(0, counters.bytes_recv - _previous.bytes_recv) / elapsed
        upload = max(0, counters.bytes_sent - _previous.bytes_sent) / elapsed

    _previous = counters
    _previous_time = now

    return {
        "download": download,
        "upload": upload,
        "received_total": counters.bytes_recv,
        "sent_total": counters.bytes_sent,
    }
