import csv
import io
import json
import platform
import subprocess
import time


def _run(command, timeout=5):
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def _nvidia_metrics():
    try:
        result = _run([
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ])
        if result.returncode != 0 or not result.stdout.strip():
            return None
        row = next(csv.reader(io.StringIO(result.stdout)))
        if len(row) < 5:
            return None

        def number(value):
            value = value.strip()
            return float(value) if value not in ("[Not Supported]", "N/A", "") else None

        return {
            "name": row[0].strip(),
            "usage": number(row[1]),
            "temperature": number(row[2]),
            "memory_used": number(row[3]),
            "memory_total": number(row[4]),
        }
    except (OSError, subprocess.TimeoutExpired, StopIteration, ValueError):
        return None


def _windows_gpu_usage():
    if platform.system() != "Windows":
        return None
    script = (
        "try { $samples = (Get-Counter '\\GPU Engine(*)\\Utilization Percentage' "
        "-ErrorAction Stop).CounterSamples; "
        "$values = @($samples | Where-Object {$_.CookedValue -ge 0} | "
        "ForEach-Object {[double]$_.CookedValue}); "
        "if ($values.Count -gt 0) { [math]::Min(100, "
        "($values | Measure-Object -Maximum).Maximum) } } catch { }"
    )
    try:
        result = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
        value = result.stdout.strip()
        if result.returncode == 0 and value:
            return round(max(0.0, min(100.0, float(value.replace(",", ".")))), 1)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return None


_gpu_cache = {"time": 0.0, "value": None}


def get_gpu_info():
    now = time.monotonic()
    if now - _gpu_cache["time"] < 30 and _gpu_cache["time"] > 0:
        return dict(_gpu_cache["value"])
    empty = {
        "name": "Не удалось определить видеокарту",
        "usage": None,
        "temperature": None,
        "memory_used": None,
        "memory_total": None,
    }
    if platform.system() != "Windows":
        _gpu_cache.update({"time": now, "value": empty})
        return dict(empty)
    metrics = _nvidia_metrics()
    if metrics:
        _gpu_cache.update({"time": now, "value": metrics})
        return dict(metrics)

    name = empty["name"]
    script = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object -ExpandProperty Name | ConvertTo-Json -Compress"
    )
    try:
        result = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=4)
        if result.returncode == 0 and result.stdout.strip():
            names = json.loads(result.stdout)
            if isinstance(names, str):
                names = [names]
            name = ", ".join(str(item) for item in names if item) or name
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass

    usage = _windows_gpu_usage()
    result = {
        "name": name,
        "usage": usage,
        "temperature": None,
        "memory_used": None,
        "memory_total": None,
    }
    _gpu_cache.update({"time": now, "value": result})
    return dict(result)
