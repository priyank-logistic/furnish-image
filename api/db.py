import os
import re
import shutil
from datetime import datetime

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from dotenv import load_dotenv

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")
COMFYUI_SERVER = os.getenv("COMFYUI_URL", "http://192.168.0.254:8188")
DEFAULT_MAX_GENERATIONS = 5
LIMIT_COUNT_STATUSES = ("pending", "processing", "completed")
DEFAULT_SECONDS_PER_JOB = 30
AVG_DURATION_SAMPLE_SIZE = 20
# Pending jobs older than this many minutes are considered stale and excluded
# from queue-depth calculations so they don't inflate ETA for new requests.
STALE_JOB_THRESHOLD_MINUTES = 15

# Root directory is one level above api/db.py
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
JSON_PATH = os.path.join(ROOT_DIR, "workflow", "EditImage-Flux.json")
PROMPTS_DIR = os.path.join(ROOT_DIR, "prompts")
# Layout: storage/[{tenant_id}/]{company_id}/{job_type}/{timestamp}_{job_id}/{source|reference|generated}.ext
# The tenant folder is only present when the request sends tenant_id (the old website does not).
STORAGE_DIR = os.path.join(ROOT_DIR, "storage")

os.makedirs(STORAGE_DIR, exist_ok=True)


def file_ext(filename: str | None, default: str = ".jpg") -> str:
    if not filename:
        return default
    _, ext = os.path.splitext(filename)
    return ext.lower() if ext else default


def is_storage_relpath(stored_name: str | None) -> bool:
    """True when DB value is a path under storage/ (new layout)."""
    if not stored_name:
        return False
    return "/" in stored_name or "\\" in stored_name


def company_storage_prefix(company_id: str, tenant_id: str | None = None) -> str:
    """Relative company folder: {tenant_id}/{company_id}, or {company_id} without a tenant."""
    tenant_id = normalize_tenant_id(tenant_id)
    return os.path.join(tenant_id, company_id) if tenant_id else company_id


def make_job_storage_dir(
    company_id: str, job_id: str, job_type: str, tenant_id: str | None = None
) -> str:
    """
    Create storage/[{tenant_id}/]{company_id}/{job_type}/{timestamp}_{job_id}/.
    Returns relative dir path stored alongside image filenames in the DB.
    """
    company_id = normalize_company_id(company_id)
    if not company_id:
        raise ValueError("company_id is required for storage")
    job_type = (job_type or "unknown").strip().lower()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    rel_dir = os.path.join(
        company_storage_prefix(company_id, tenant_id), job_type, f"{timestamp}_{job_id}"
    )
    os.makedirs(os.path.join(STORAGE_DIR, rel_dir), exist_ok=True)
    return rel_dir


def job_image_relpath(rel_dir: str, role: str, ext: str) -> str:
    if not ext.startswith("."):
        ext = f".{ext}"
    return os.path.join(rel_dir, f"{role}{ext}")


def storage_abs_path(rel_path: str) -> str:
    return os.path.join(STORAGE_DIR, rel_path)


def resolve_image_path(stored_name: str | None) -> str | None:
    """
    Resolve a DB filename to an absolute path.
    Supports storage/ paths.
    """
    if not stored_name:
        return None
    if os.path.isabs(stored_name) and os.path.exists(stored_name):
        return stored_name

    storage_path = os.path.join(STORAGE_DIR, stored_name)
    if os.path.exists(storage_path):
        return storage_path

    # Nested path that is not on disk yet (e.g. about to write generated)
    if is_storage_relpath(stored_name):
        return storage_path
    return None


def save_job_input_images(
    company_id: str,
    job_id: str,
    source_file,
    source_filename: str | None,
    job_type: str,
    ref_file=None,
    ref_filename: str | None = None,
    ref_src_path: str | None = None,
    tenant_id: str | None = None,
) -> tuple[str, str | None]:
    """
    Save source (+ reference upload or copy) into the job storage folder.
    Returns (source_relpath, reference_relpath).
    """
    rel_dir = make_job_storage_dir(company_id, job_id, job_type, tenant_id)

    source_rel = job_image_relpath(rel_dir, "source", file_ext(source_filename))
    with open(storage_abs_path(source_rel), "wb") as f:
        shutil.copyfileobj(source_file, f)

    ref_rel = None
    if ref_file is not None:
        ref_rel = job_image_relpath(rel_dir, "reference", file_ext(ref_filename))
        with open(storage_abs_path(ref_rel), "wb") as f:
            shutil.copyfileobj(ref_file, f)
    elif ref_src_path:
        ref_rel = job_image_relpath(rel_dir, "reference", file_ext(ref_src_path))
        shutil.copy2(ref_src_path, storage_abs_path(ref_rel))

    return source_rel, ref_rel


def generated_relpath_for_source(source_relpath: str, comfy_filename: str | None = None) -> str:
    """Build generated image relative path in the same job folder as source."""
    rel_dir = os.path.dirname(source_relpath)
    return job_image_relpath(rel_dir, "generated", file_ext(comfy_filename, ".png"))

def ensure_database_exists():
    """Auto-creates the target database if it does not already exist."""
    if not DATABASE_URL:
        return
    try:
        # Parse the target DB name from the URL
        db_name = DATABASE_URL.rstrip("/").split("/")[-1].split("?")[0]
        # Build a connection URL pointing to the default 'postgres' maintenance database
        admin_url = DATABASE_URL[:DATABASE_URL.rfind("/" + db_name)] + "/postgres"
        conn = psycopg2.connect(admin_url)
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
        if not cursor.fetchone():
            cursor.execute(f'CREATE DATABASE "{db_name}"')
            print(f"Database '{db_name}' created successfully.")
        else:
            print(f"Database '{db_name}' already exists.")
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Warning: could not auto-create database: {e}")

def init_db():
    if DATABASE_URL:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS image_jobs (
                    id VARCHAR(255) PRIMARY KEY,
                    source_image_filename VARCHAR(500),
                    reference_image_filename VARCHAR(500),
                    status VARCHAR(50) DEFAULT 'pending',
                    output_image_filename VARCHAR(500),
                    error_message TEXT,
                    job_type VARCHAR(50) DEFAULT 'sofa',
                    alignment VARCHAR(50),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # Add columns if table already existed without them
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'pending'")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS output_image_filename VARCHAR(500)")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS error_message TEXT")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS job_type VARCHAR(50) DEFAULT 'sofa'")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS alignment VARCHAR(50)")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS locked_at TIMESTAMP")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS duration_seconds INT")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS company_id VARCHAR(255)")
            cursor.execute("ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS tenant_id VARCHAR(255)")
            cursor.execute(
                "ALTER TABLE image_jobs ADD COLUMN IF NOT EXISTS estimated_completion_seconds INT"
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_image_jobs_company_completed
                ON image_jobs (company_id, created_at DESC)
                WHERE status = 'completed' AND company_id IS NOT NULL
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_image_jobs_company_created
                ON image_jobs (company_id, created_at DESC)
                WHERE company_id IS NOT NULL
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_image_jobs_company_status
                ON image_jobs (company_id, status)
                WHERE company_id IS NOT NULL
                """
            )
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS generation_settings (
                    id INT PRIMARY KEY,
                    max_generations INT NOT NULL DEFAULT 5,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute(
                "INSERT INTO generation_settings (id, max_generations) VALUES (1, %s) ON CONFLICT (id) DO NOTHING",
                (DEFAULT_MAX_GENERATIONS,),
            )
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS measurement_jobs (
                    id VARCHAR(255) PRIMARY KEY,
                    company_id VARCHAR(255) NOT NULL,
                    project_id VARCHAR(255) NOT NULL,
                    doc_type VARCHAR(50) NOT NULL,
                    image_path VARCHAR(1000),
                    result_json JSONB NOT NULL,
                    status VARCHAR(50) DEFAULT 'completed',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("ALTER TABLE measurement_jobs ADD COLUMN IF NOT EXISTS tenant_id VARCHAR(255)")
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_measurement_jobs_company_project
                ON measurement_jobs (company_id, project_id, created_at DESC)
                """
            )
            conn.commit()
            cursor.close()
            conn.close()
            print("Database initialized successfully.")
        except Exception as e:
            print(f"Failed to initialize database: {e}")

def normalize_company_id(company_id: str | None) -> str | None:
    if not company_id:
        return None
    stripped = company_id.strip()
    return stripped if stripped else None


def normalize_tenant_id(tenant_id: str | None) -> str | None:
    """
    Trimmed tenant_id, or None when missing/blank (old website).
    Raises ValueError if it is not safe to use as a folder name.
    """
    stripped = (tenant_id or "").strip()
    if not stripped:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}", stripped):
        raise ValueError(
            "tenant_id may only contain letters, numbers, '.', '_' and '-' (max 100 characters)"
        )
    return stripped


def set_estimated_completion_seconds(job_id: str, seconds: int) -> None:
    if not DATABASE_URL:
        return
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE image_jobs SET estimated_completion_seconds = %s WHERE id = %s",
            (seconds, job_id),
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Failed to set estimated_completion_seconds: {e}")


def log_job_to_db(
    job_id,
    source_img,
    ref_img,
    job_type="sofa",
    status="pending",
    alignment=None,
    company_id=None,
    tenant_id=None,
) -> int | None:
    """Insert job, store ETA seconds from queue depth, and return that estimate."""
    company_id = normalize_company_id(company_id)
    tenant_id = normalize_tenant_id(tenant_id)
    if not DATABASE_URL:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO image_jobs (
                id, source_image_filename, reference_image_filename,
                status, job_type, alignment, company_id, tenant_id
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (job_id, source_img, ref_img, status, job_type, alignment, company_id, tenant_id),
        )
        conn.commit()
        cursor.close()
        conn.close()

        estimate = get_estimated_completion_seconds(job_id, job_type)
        set_estimated_completion_seconds(job_id, estimate)
        return estimate
    except Exception as e:
        print(f"Failed to log job to DB: {e}")
        return None

def update_job_status(job_id, status, error_msg=None, output_img=None):
    if DATABASE_URL:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE image_jobs SET status = %s, error_message = %s, output_image_filename = %s WHERE id = %s",
                (status, error_msg, output_img, job_id)
            )
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"Failed to update job status: {e}")


def complete_job(job_id, output_img=None):
    """Mark job completed and store wall-clock duration since locked_at (or created_at)."""
    if not DATABASE_URL:
        return
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE image_jobs
            SET status = 'completed',
                error_message = NULL,
                output_image_filename = %s,
                duration_seconds = GREATEST(
                    1,
                    EXTRACT(EPOCH FROM (NOW() - COALESCE(locked_at, created_at)))::int
                )
            WHERE id = %s
            """,
            (output_img, job_id),
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Failed to complete job: {e}")


def count_jobs_ahead(job_id: str) -> int:
    if not DATABASE_URL:
        return 0
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*)::int
            FROM image_jobs j
            INNER JOIN image_jobs me ON me.id = %s
            WHERE j.status = 'pending'
              AND j.created_at >= NOW() - INTERVAL '%s minutes'
              AND (
                j.created_at < me.created_at
                OR (j.created_at = me.created_at AND j.id < me.id)
              )
            """,
            (job_id, STALE_JOB_THRESHOLD_MINUTES),
        )
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        return int(row[0]) if row else 0
    except Exception as e:
        print(f"Failed to count jobs ahead: {e}")
        return 0


def fetch_pending_job_types_ahead(job_id: str) -> list[str]:
    """Returns pending job types queued ahead of the given job."""
    if not DATABASE_URL:
        return []
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT j.job_type
            FROM image_jobs j
            INNER JOIN image_jobs me ON me.id = %s
            WHERE j.status = 'pending'
              AND j.created_at >= NOW() - INTERVAL '%s minutes'
              AND (
                j.created_at < me.created_at
                OR (j.created_at = me.created_at AND j.id < me.id)
              )
            ORDER BY j.created_at ASC, j.id ASC
            """,
            (job_id, STALE_JOB_THRESHOLD_MINUTES),
        )
        rows = cursor.fetchall()
        cursor.close()
        conn.close()
        return [row[0] for row in rows if row and row[0]]
    except Exception as e:
        print(f"Failed to fetch pending job types ahead: {e}")
        return []


def _avg_duration_seconds(job_type: str | None, limit: int) -> int | None:
    if not DATABASE_URL:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        if job_type:
            cursor.execute(
                """
                SELECT AVG(duration_seconds)::int
                FROM (
                    SELECT duration_seconds
                    FROM image_jobs
                    WHERE status = 'completed'
                      AND job_type = %s
                      AND duration_seconds IS NOT NULL
                    ORDER BY created_at DESC
                    LIMIT %s
                ) recent
                """,
                (job_type, limit),
            )
        else:
            cursor.execute(
                """
                SELECT AVG(duration_seconds)::int
                FROM (
                    SELECT duration_seconds
                    FROM image_jobs
                    WHERE status = 'completed'
                      AND duration_seconds IS NOT NULL
                    ORDER BY created_at DESC
                    LIMIT %s
                ) recent
                """,
                (limit,),
            )
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if row and row[0] is not None:
            return int(row[0])
    except Exception as e:
        print(f"Failed to fetch average duration: {e}")
    return None


def resolve_avg_seconds_per_job(job_type: str) -> int:
    avg = _avg_duration_seconds(job_type, AVG_DURATION_SAMPLE_SIZE)
    if avg is not None:
        return avg
    avg = _avg_duration_seconds(None, AVG_DURATION_SAMPLE_SIZE)
    if avg is not None:
        return avg
    return DEFAULT_SECONDS_PER_JOB


def get_estimated_completion_seconds(job_id: str, job_type: str) -> int:
    total_seconds = 0

    # Add expected time for each pending job ahead based on that job's type.
    for queued_job_type in fetch_pending_job_types_ahead(job_id):
        total_seconds += resolve_avg_seconds_per_job(queued_job_type)

    # Add expected time for the current job.
    total_seconds += resolve_avg_seconds_per_job(job_type)
    return total_seconds

def fetch_job_details(job_id):
    if DATABASE_URL:
        try:
            conn = psycopg2.connect(DATABASE_URL)
            cursor = conn.cursor()
            cursor.execute("SELECT status, error_message, output_image_filename, job_type FROM image_jobs WHERE id = %s", (job_id,))
            job = cursor.fetchone()
            cursor.close()
            conn.close()
            return job
        except Exception as e:
            print(f"Failed to fetch job details: {e}")
    return None


def fetch_last_completed_job(
    company_id: str, job_type: str | None = None, tenant_id: str | None = None
):
    """Latest completed job for a company, optionally filtered by job_type."""
    company_id = normalize_company_id(company_id)
    tenant_id = normalize_tenant_id(tenant_id)
    if not DATABASE_URL or not company_id:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        if job_type:
            cursor.execute(
                """
                SELECT id, output_image_filename, job_type, created_at
                FROM image_jobs
                WHERE company_id = %s
                  AND tenant_id IS NOT DISTINCT FROM %s
                  AND status = 'completed'
                  AND output_image_filename IS NOT NULL
                  AND job_type = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (company_id, tenant_id, job_type),
            )
        else:
            cursor.execute(
                """
                SELECT id, output_image_filename, job_type, created_at
                FROM image_jobs
                WHERE company_id = %s
                  AND tenant_id IS NOT DISTINCT FROM %s
                  AND status = 'completed'
                  AND output_image_filename IS NOT NULL
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (company_id, tenant_id),
            )
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if not row:
            return None
        job_id, output_filename, row_job_type, created_at = row
        return {
            "job_id": job_id,
            "output_image_filename": output_filename,
            "job_type": row_job_type,
            "created_at": created_at.isoformat() if created_at else None,
        }
    except Exception as e:
        print(f"Failed to fetch last completed job: {e}")
    return None


def fetch_last_generation(
    company_id: str, job_type: str | None = None, tenant_id: str | None = None
):
    """Latest job for a company (any status), optionally filtered by job_type."""
    company_id = normalize_company_id(company_id)
    tenant_id = normalize_tenant_id(tenant_id)
    if not DATABASE_URL or not company_id:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        if job_type:
            cursor.execute(
                """
                SELECT id, status, output_image_filename, job_type, created_at,
                       estimated_completion_seconds, error_message,
                       CASE
                         WHEN estimated_completion_seconds IS NULL THEN NULL
                         ELSE GREATEST(
                           0,
                           estimated_completion_seconds
                             - EXTRACT(EPOCH FROM (NOW() - created_at))::int
                         )
                       END AS remaining_seconds
                FROM image_jobs
                WHERE company_id = %s
                  AND tenant_id IS NOT DISTINCT FROM %s
                  AND job_type = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (company_id, tenant_id, job_type),
            )
        else:
            cursor.execute(
                """
                SELECT id, status, output_image_filename, job_type, created_at,
                       estimated_completion_seconds, error_message,
                       CASE
                         WHEN estimated_completion_seconds IS NULL THEN NULL
                         ELSE GREATEST(
                           0,
                           estimated_completion_seconds
                             - EXTRACT(EPOCH FROM (NOW() - created_at))::int
                         )
                       END AS remaining_seconds
                FROM image_jobs
                WHERE company_id = %s
                  AND tenant_id IS NOT DISTINCT FROM %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (company_id, tenant_id),
            )
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if not row:
            return None
        (
            job_id,
            status,
            output_filename,
            row_job_type,
            created_at,
            estimated_seconds,
            error_message,
            remaining_seconds,
        ) = row
        return {
            "job_id": job_id,
            "status": status,
            "output_image_filename": output_filename,
            "job_type": row_job_type,
            "created_at": created_at.isoformat() if created_at else None,
            "estimated_completion_seconds": estimated_seconds,
            "remaining_seconds": remaining_seconds,
            "error_message": error_message,
        }
    except Exception as e:
        print(f"Failed to fetch last generation: {e}")
    return None

def count_company_generation_jobs(company_id: str, tenant_id: str | None = None) -> int:
    """Jobs that count toward a company's image generation limit."""
    company_id = normalize_company_id(company_id)
    tenant_id = normalize_tenant_id(tenant_id)
    if not DATABASE_URL or not company_id:
        return 0
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) FROM image_jobs
            WHERE company_id = %s
              AND tenant_id IS NOT DISTINCT FROM %s
              AND status = ANY(%s)
            """,
            (company_id, tenant_id, list(LIMIT_COUNT_STATUSES)),
        )
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        return int(row[0]) if row else 0
    except Exception as e:
        print(f"Failed to count company generation jobs: {e}")
        return 0


def get_company_generation_quota(company_id: str, tenant_id: str | None = None) -> dict:
    used = count_company_generation_jobs(company_id, tenant_id)
    max_gen = get_max_generations()
    return {
        "used": used,
        "max": max_gen,
        "remaining": max(0, max_gen - used),
    }


def company_may_generate(
    company_id: str | None, tenant_id: str | None = None
) -> tuple[bool, dict, str | None]:
    normalized = normalize_company_id(company_id)
    if not normalized:
        return False, {}, "company_id is required"
    # TEMP: skip generation limit — still require company_id for storage/sorting
    return True, get_company_generation_quota(normalized, tenant_id), None


def get_max_generations():
    """Returns the global per-company generation limit (default 5 if unset)."""
    if not DATABASE_URL:
        return DEFAULT_MAX_GENERATIONS
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute("SELECT max_generations FROM generation_settings WHERE id = 1")
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if row:
            return int(row[0])
    except Exception as e:
        print(f"Failed to fetch max_generations: {e}")
    return DEFAULT_MAX_GENERATIONS


def set_max_generations(value: int):
    """Updates the global generation limit. Returns new value or None on failure."""
    if not DATABASE_URL:
        return None
    try:
        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO generation_settings (id, max_generations, updated_at)
            VALUES (1, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (id) DO UPDATE
            SET max_generations = EXCLUDED.max_generations,
                updated_at = CURRENT_TIMESTAMP
            RETURNING max_generations
            """,
            (value,),
        )
        row = cursor.fetchone()
        conn.commit()
        cursor.close()
        conn.close()
        return int(row[0]) if row else None
    except Exception as e:
        print(f"Failed to set max_generations: {e}")
        return None


def delete_job_files(source_image, reference_image, output_image):
    def try_remove(path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except Exception as e:
                print(f"Failed to delete {path}: {e}")

    job_dir = None
    for stored_name in (source_image, reference_image, output_image):
        path = resolve_image_path(stored_name)
        if path:
            try_remove(path)
            if is_storage_relpath(stored_name):
                job_dir = os.path.dirname(path)

    # Remove empty job folder under storage/ when all files are gone
    if job_dir and os.path.isdir(job_dir):
        try:
            if not os.listdir(job_dir):
                os.rmdir(job_dir)
        except Exception as e:
            print(f"Failed to remove job dir {job_dir}: {e}")


def save_measurement_job(
    job_id: str,
    company_id: str,
    project_id: str,
    doc_type: str,
    image_path: str,
    result_json: dict,
    status: str = "completed",
    tenant_id: str | None = None,
) -> None:
    """Persist measurement extract result as JSONB."""
    if not DATABASE_URL:
        return
    try:
        from psycopg2.extras import Json

        conn = psycopg2.connect(DATABASE_URL)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO measurement_jobs (
                id, company_id, project_id, doc_type, image_path, result_json, status, tenant_id
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                job_id,
                normalize_company_id(company_id) or company_id,
                project_id.strip(),
                doc_type,
                image_path,
                Json(result_json),
                status,
                normalize_tenant_id(tenant_id),
            ),
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Failed to save measurement job: {e}")
        raise

