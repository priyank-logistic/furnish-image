import subprocess

GPU_THRESHOLD = 90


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

    if util >= threshold or mem_percent >= threshold:
        print("GPU load too high — request rejected")
        return False, "Image generation is temporarily unavailable due to high demand. Please try again in a few minutes."
    return True, f"OK (util: {util}%, mem: {mem_percent:.1f}%)"
