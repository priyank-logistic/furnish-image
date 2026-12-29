import json
import os
import random
import asyncio
import psycopg2
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.db import (
    init_db,
    ensure_database_exists,
    update_job_status,
    complete_job,
    resolve_image_path,
    is_storage_relpath,
    generated_relpath_for_source,
    storage_abs_path,
    file_ext,
    DATABASE_URL,
    JSON_PATH,
    PROMPTS_DIR,
)
from api.curtain import router as curtain_router
from api.wall import router as wall_router
from api.sofa import router as sofa_router
from api.sofa_placement import router as sofa_placement_router
from api.windows import router as windows_router
from api.floor import router as floor_router
from api.comfyui import upload_image_to_comfyui, send_prompt_to_comfyui, poll_job_status
from api.generation_settings import router as image_limit_router
from api.company_jobs import router as company_jobs_router
from api.measurement import router as measurement_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure the local PostgreSQL database exists, then init schema
    ensure_database_exists()
    init_db()
    
    # Start the shared background queue worker
    worker_task = asyncio.create_task(queue_worker())
    yield
    worker_task.cancel()

# Initialize FastAPI application
app = FastAPI(
    title="Furnish Design and Placement API",
    description="Consolidated backend for Curtain, Windows, Wall, Sofa, Floor, and Measurement extraction.",
    version="1.0.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include sub-routers from api folder
app.include_router(curtain_router)
app.include_router(wall_router)
app.include_router(sofa_router)
app.include_router(sofa_placement_router)
app.include_router(windows_router)
app.include_router(floor_router)
# app.include_router(image_limit_router)
app.include_router(company_jobs_router)
app.include_router(measurement_router)

async def queue_worker():
    """Shared background queue worker that processes pending tasks sequentially."""
    print("Background queue worker started.")

    # Ensure the locked_at column exists (added to support in-progress locking
    # without changing the visible 'status' field away from 'pending')
    if DATABASE_URL:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            cursor = conn.cursor()
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS locked_at TIMESTAMP")
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"Warning: could not add locked_at column: {e}")

    while True:
        if not DATABASE_URL:
            await asyncio.sleep(5)
            continue

        job_id = None
        try:
            conn = psycopg2.connect(DATABASE_URL)
            cursor = conn.cursor()
            # Pick the oldest pending job that is NOT currently locked by another worker.
            # locked_at IS NULL means no worker has claimed it yet.
            cursor.execute(
                "SELECT id, source_image_filename, reference_image_filename, job_type "
                "FROM image_jobs "
                "WHERE status = 'pending' AND locked_at IS NULL "
                "ORDER BY created_at ASC LIMIT 1 FOR UPDATE SKIP LOCKED"
            )
            job = cursor.fetchone()

            if not job:
                conn.commit()
                cursor.close()
                conn.close()
                await asyncio.sleep(2)
                continue

            job_id, source_img_name, ref_img_name, job_type = job
            # Stamp locked_at to prevent another worker from picking this job,
            # but keep status = 'pending' so clients see the correct DB state.
            cursor.execute(
                "UPDATE image_jobs SET locked_at = NOW() WHERE id = %s", (job_id,)
            )
            conn.commit()
            cursor.close()
            conn.close()

            print(f"Worker processing job {job_id} ({job_type})")

            # Resolve images from storage layout.
            source_img_path = resolve_image_path(source_img_name)
            ref_img_path = resolve_image_path(ref_img_name)
            if not source_img_path or not os.path.exists(source_img_path):
                raise FileNotFoundError(f"Source image not found: {source_img_name}")
            if not ref_img_path or not os.path.exists(ref_img_path):
                raise FileNotFoundError(f"Reference image not found: {ref_img_name}")

            # Unique ComfyUI upload names (avoid collisions like source.jpg)
            comfy_source_name = upload_image_to_comfyui(
                source_img_path, f"{job_id}_source{file_ext(source_img_name)}"
            )
            comfy_ref_name = upload_image_to_comfyui(
                ref_img_path, f"{job_id}_reference{file_ext(ref_img_name)}"
            )

            # Read workflow template
            with open(JSON_PATH, "r") as f:
                workflow = json.load(f)

            # Prompt path is prompts/{job_type}.txt (mirrors job_type folders).
            # A job-specific temp file prompts/{job_id}.txt overrides when present.
            job_prompt_file = os.path.join(PROMPTS_DIR, f"{job_id}.txt")
            prompt_file = os.path.join(PROMPTS_DIR, f"{job_type}.txt") if job_type else None
            if os.path.exists(job_prompt_file):
                with open(job_prompt_file, "r", encoding="utf-8") as f:
                    prompt_text = f.read()
            elif prompt_file and os.path.exists(prompt_file):
                with open(prompt_file, "r", encoding="utf-8") as f:
                    prompt_text = f.read()
            elif isinstance(job_type, str) and job_type.startswith("sofa-placement/"):
                raise FileNotFoundError(
                    f"Sofa placement prompt not found for job_type={job_type!r}"
                )
            else:
                prompt_text = ""

            print(f"  Prompt preview (first 80 chars): {prompt_text[:80]!r}")

            # Update workflow JSON
            if "198" in workflow:
                workflow["198"]["inputs"]["image"] = comfy_source_name
            if "213" in workflow:
                workflow["213"]["inputs"]["image"] = comfy_ref_name
            if "163" in workflow:
                workflow["163"]["inputs"]["seed"] = random.randint(1, 999999999999999)
            if "6" in workflow:
                workflow["6"]["inputs"]["text"] = prompt_text

            # Trigger ComfyUI generation
            comfyui_response = send_prompt_to_comfyui(workflow)
            prompt_id = comfyui_response["prompt_id"]

            # Poll for completion — status transitions directly pending → completed/failed
            if not is_storage_relpath(source_img_name):
                raise ValueError(f"Job {job_id} does not use storage path for source image")

            gen_rel = generated_relpath_for_source(source_img_name)
            output_file = await poll_job_status(
                prompt_id,
                dest_path=storage_abs_path(gen_rel),
                db_path=gen_rel,
            )

            if output_file:
                complete_job(job_id, output_img=output_file)
                print(f"Job {job_id} generated successfully -> {output_file}")
            else:
                update_job_status(job_id, "failed", error_msg="Timeout waiting for generation.")

        except Exception as e:
            print(f"Worker error on job {job_id}: {str(e)}")
            if job_id:
                try:
                    update_job_status(job_id, "failed", error_msg=str(e))
                except:
                    pass
        finally:
            if job_id:
                job_prompt_file = os.path.join(PROMPTS_DIR, f"{job_id}.txt")
                if os.path.exists(job_prompt_file):
                    try:
                        os.remove(job_prompt_file)
                    except Exception as ex:
                        print(f"Failed to delete temporary prompt file: {ex}")

        await asyncio.sleep(1)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
