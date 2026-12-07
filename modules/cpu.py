import platform
import subprocess
import json
import time

import psutil


_temperature_cache = {"value": None, "time": 0.0, "checked": False}


def _windows_cpu_temperature():
    """Best-effort ACPI temperature; many PCs do not expose a useful CPU sensor."""
    now = time.monotonic()
    if _temperature_cache["checked"] and now - _temperature_cache["time"] < 30:
        return _temperature_cache["value"]
    _temperature_cache.update({"time": now, "checked": True})
    if platform.system() != "Windows":
        return None
    script = (
        "$items = Get-CimInstance -Namespace root/wmi "
        "-ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop; "
        "$items | Select-Object -ExpandProperty CurrentTemperature | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=4, check=False
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        values = json.loads(result.stdout)
        if not isinstance(values, list):
            values = [values]
        temperatures = [(float(value) / 10.0) - 273.15 for value in values]
        plausible = [value for value in temperatures if -10 <= value <= 120]
        value = round(max(plausible), 1) if plausible else None
        _temperature_cache["value"] = value
        return value
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        _temperature_cache["value"] = None
        return None


def get_cpu_info():
    frequency = psutil.cpu_freq()
    temperature = None
    try:
        sensors = psutil.sensors_temperatures()
        candidates = []
        for entries in sensors.values():
            for entry in entries:
                label = (entry.label or "").lower()
                if entry.current is not None and ("cpu" in label or "package" in label or "core" in label):
                    candidates.append(float(entry.current))
        if candidates:
            temperature = round(max(candidates), 1)
    except (AttributeError, OSError):
        pass
    if temperature is None:
        temperature = _windows_cpu_temperature()
    return {
        "usage": psutil.cpu_percent(interval=None),
        "cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        "threads": psutil.cpu_count(logical=True) or 1,
        "frequency": frequency.current if frequency else 0,
        "temperature": temperature,
    }
