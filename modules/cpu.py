import psutil

def get_cpu_info():
    return {
        "usage": psutil.cpu_percent(interval=None),
        "cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        "threads": psutil.cpu_count(logical=True) or 1,
        "frequency": psutil.cpu_freq().current if psutil.cpu_freq() else 0,
    }
