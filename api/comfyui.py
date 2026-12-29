import os
import asyncio
import requests

from .db import COMFYUI_SERVER


def upload_image_to_comfyui(file_path: str, filename: str):
    """Uploads a local image file to ComfyUI input directory."""
    upload_url = f"{COMFYUI_SERVER}/upload/image"
    try:
        with open(file_path, "rb") as f:
            files = {"image": (filename, f)}
            data = {"overwrite": "true"}
            response = requests.post(upload_url, files=files, data=data)
            response.raise_for_status()
            return response.json().get("name", filename)
    except Exception as e:
        print(f"Failed to upload {filename} to ComfyUI: {e}")
        return filename


def send_prompt_to_comfyui(prompt_workflow):
    """Sends the modified JSON workflow to ComfyUI for execution."""
    try:
        p = {"prompt": prompt_workflow}
        response = requests.post(f"{COMFYUI_SERVER}/prompt", json=p)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.HTTPError as e:
        error_msg = f"HTTP Error {e.response.status_code}: {e.response.text}"
        print(f"Error sending prompt to ComfyUI: {error_msg}")
        raise Exception(f"ComfyUI Error: {error_msg}")
    except Exception as e:
        print(f"Error sending prompt to ComfyUI: {e}")
        raise Exception(f"ComfyUI Error: {str(e)}")


async def poll_job_status(prompt_id: str, dest_path: str | None = None, db_path: str | None = None):
    """
    Polls ComfyUI history to download output image when generation completes.

    dest_path: absolute path to write the file (new storage layout).
    db_path: value to store in DB when using dest_path (relative storage path).
    Storage-only mode requires both `dest_path` and `db_path`.
    """
    if not dest_path or not db_path:
        raise ValueError("poll_job_status requires dest_path and db_path in storage-only mode")

    import urllib.parse
    for _ in range(300):  # Poll for up to 10 minutes
        try:
            history_resp = requests.get(f"{COMFYUI_SERVER}/history/{prompt_id}")
            if history_resp.status_code == 200:
                history = history_resp.json()
                if prompt_id in history:
                    outputs = history[prompt_id].get("outputs", {})
                    for node_id, output in outputs.items():
                        if "images" in output:
                            for img_info in output["images"]:
                                filename = img_info["filename"]
                                params = {
                                    "filename": filename,
                                    "subfolder": img_info.get("subfolder", ""),
                                    "type": img_info.get("type", "output")
                                }
                                query_string = urllib.parse.urlencode(params)
                                download_url = f"{COMFYUI_SERVER}/view?{query_string}"
                                dl_resp = requests.get(download_url)
                                if dl_resp.status_code == 200:
                                    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                                    with open(dest_path, "wb") as f:
                                        f.write(dl_resp.content)
                                    return db_path
        except Exception as e:
            print(f"Polling error: {e}")
        await asyncio.sleep(2)
    return None
