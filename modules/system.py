import platform
import socket
import psutil

def get_system_info():
    return {
        "os": platform.platform(),
        "computer": platform.node(),
        "processor": platform.processor() or "Не определён",
        "architecture": platform.machine(),
        "cores": psutil.cpu_count(logical=False) or "—",
        "threads": psutil.cpu_count(logical=True) or "—",
        "boot_time": psutil.boot_time(),
        "hostname": socket.gethostname(),
    }
