import platform
import subprocess
import json

def get_gpu_info():
    if platform.system() != "Windows":
        return {"name": "Информация недоступна", "usage": None, "memory": None}

    script = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object -ExpandProperty Name | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=4, check=False
        )
        if result.returncode == 0 and result.stdout.strip():
            names = json.loads(result.stdout)
            if isinstance(names, str):
                names = [names]
            name = ", ".join(str(item) for item in names if item)
            return {"name": name or "Не обнаружена", "usage": None, "memory": None}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass

    return {"name": "Не удалось определить видеокарту", "usage": None, "memory": None}
