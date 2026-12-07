import platform
import subprocess
import json

import psutil


def _windows_cpu_temperature():
    """Best-effort ACPI temperature; many PCs do not expose a useful CPU sensor."""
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
        return round(max(plausible), 1) if plausible else None
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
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
