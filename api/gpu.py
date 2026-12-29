import subprocess
import time

import requests

from .db import COMFYUI_SERVER

GPU_THRESHOLD = 90
# How long to wait for idle models to leave GPU memory before rejecting a request.
FREE_MEMORY_WAIT_SECONDS = 5


def get_gpu_usage() -> tuple[int, float]:
    """Return (utilization %, memory %) for the first GPU."""
    result = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=utilization.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError(result.stderr.strip() or "nvidia-smi failed")

    util_s, mem_used_s, mem_total_s = result.stdout.strip().splitlines()[0].split(",")
    util = int(util_s.strip())
    mem_percent = (int(mem_used_s.strip()) / int(mem_total_s.strip())) * 100
    return util, mem_percent


def _unload_comfyui() -> bool:
    """Ask ComfyUI to unload its cached models, unless it has work queued or running."""
    queue = requests.get(f"{COMFYUI_SERVER}/queue", timeout=3).json()
    if queue.get("queue_running") or queue.get("queue_pending"):
        return False
    requests.post(
        f"{COMFYUI_SERVER}/free",
        json={"unload_models": True, "free_memory": True},
        timeout=3,
    ).raise_for_status()
    return True


def _unload_ollama() -> bool:
    """Unload this API's measurement model if Ollama is keeping it in memory."""
    from .measurement_service.config import MODEL, client

    if not any(m.model == MODEL for m in client.ps().models):
        return False
    client.generate(model=MODEL, keep_alive=0)
    return True


def _free_idle_memory(threshold: float) -> tuple[int, float]:
    """Unload idle models until memory drops below threshold. Returns the latest usage."""
    util, mem_percent = get_gpu_usage()
    for name, unload in (("ComfyUI", _unload_comfyui), ("Ollama", _unload_ollama)):
        try:
            if not unload():
                continue
        except Exception as e:
            print(f"Could not free {name} GPU memory: {e}")
            continue
        deadline = time.monotonic() + FREE_MEMORY_WAIT_SECONDS
        while time.monotonic() < deadline:
            time.sleep(0.5)
            util, mem_percent = get_gpu_usage()
            if mem_percent < threshold:
                print(f"Freed idle {name} models — mem now {mem_percent:.1f}%")
                return util, mem_percent
    return util, mem_percent


def gpu_is_available(threshold: float = GPU_THRESHOLD) -> tuple[bool, str]:
    """
    Returns (ok, message).
    Fail-open if nvidia-smi is unavailable so the API still works without a local GPU.
    """
    try:
        util, mem_percent = get_gpu_usage()
    except Exception as e:
        print(f"GPU check skipped: {e}")
        return True, f"GPU check skipped: {e}"

    print(f"GPU usage — util: {util}%, mem: {mem_percent:.1f}% (threshold: {threshold}%)")

    # Models stay cached in GPU memory after a job. If the GPU is idle, unload them
    # instead of rejecting the request.
    if mem_percent >= threshold and util < threshold:
        try:
            util, mem_percent = _free_idle_memory(threshold)
        except Exception as e:
            print(f"Could not free GPU memory: {e}")

    if util >= threshold or mem_percent >= threshold:
        print("GPU load too high — request rejected")
        return False, "Image generation is temporarily unavailable due to high demand. Please try again in a few minutes."
    return True, f"OK (util: {util}%, mem: {mem_percent:.1f}%)"
