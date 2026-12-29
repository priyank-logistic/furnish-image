# Furnish Image API

A FastAPI backend that uses ComfyUI for AI-powered interior design edits, and Ollama vision for extracting measurements from handwritten notes or table sheets.

**Base URL:** `http://0.0.0.0:8000`

---

## Features

- **Curtain Edit** — Replace curtains in a room using a reference design image
- **Sofa Edit** — Replace sofa fabric/style using a reference image
- **Sofa Placement** — Place a sofa asset into a room by shape (`simple` / `lshape` / `cshape`) and direction
- **Windows Edit** — Apply American or Roller window curtain styles
- **Wall Edit** — Apply a new wall texture or design to a room
- **Floor Edit** — Replace flooring using a reference material (`tiles` / `wooden`)
- **Measurement Extract** — Extract room measurements from a notebook photo or tablesheet image via Ollama vision (`NOTEBOOK` / `TABLESHEET`)
- **Company Jobs** — Track generation usage and retrieve job outputs by company

---

## Getting Started

### Prerequisites

- Python 3.10+
- ComfyUI running locally (for image-edit endpoints)
- Ollama running with a vision model (for measurement extraction)
- PostgreSQL database

### Installation

```bash
git clone <repo-url>
cd Furnish_image

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

### Configuration

Fill in the `.env` file:

```env
DATABASE_URL=postgresql://user:password@localhost:5432/furnish_db
COMFYUI_URL=http://localhost:8188
ollama_url=http://localhost:11434
ollama_model=your-vision-model
```

### Run the Server

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

---

## Active Endpoints

> All image upload endpoints use `multipart/form-data`.  
> Image-edit jobs are processed asynchronously — submit a job, then poll or fetch the result.  
> Measurement extract is synchronous and returns structured JSON immediately.

### Curtain

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/curtain-edit` | Submit a curtain edit job |
| `GET` | `/curtain-by-job/{job_id}` | Get the generated output image |

### Sofa

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/sofa-edit` | Submit a sofa design edit job |
| `GET` | `/sofa-by-job/{job_id}` | Get the generated output image |

### Sofa Placement

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/sofa-placement` | Place sofa into a room (`shape`: `simple`/`lshape`/`cshape`, `direction`: `left`/`center`/`right`; cshape = `center` only) |
| `GET` | `/sofa-placement-by-job/{job_id}` | Get the generated sofa placement image |

### Windows

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/windows-edit` | Submit a window curtain edit job (`type`: `american` or `roller`) |
| `GET` | `/windows-by-job/{job_id}` | Get the generated output image |

### Wall

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/wall-edit` | Submit a wall design edit job |
| `GET` | `/wall-by-job/{job_id}` | Get the generated output image |

### Floor

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/floor-edit` | Submit a floor edit job (`floor_type`: `tiles` or `wooden`) |
| `GET` | `/floor-by-job/{job_id}` | Get the generated output image |

### Measurement

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/measurement/analyze` | Extract measurements from an image (`doc_type`: `NOTEBOOK` or `TABLESHEET`; requires `project_id`, `company_id`, and `file`; optional `tenant_id`) |

**Form fields:** `file` (image), `doc_type` (`NOTEBOOK` \| `TABLESHEET`, default `NOTEBOOK`), `project_id`, `company_id`, `tenant_id` (optional)

**Response shape:**

```json
{
  "project_id": "...",
  "company_id": "...",
  "rooms": [
    {
      "area_name": "Living Room",
      "areas": [
        {
          "reference_text": "",
          "measurement_unit": "ft",
          "width": "4.5",
          "height": "7",
          "quantity": 1,
          "note": ""
        }
      ]
    }
  ]
}
```

### Company Jobs

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/companies/{company_id}/generation-usage` | Get generation usage stats for a company |
| `GET` | `/companies/{company_id}/last-generation` | Get the last generation job for a company |
| `GET` | `/jobs/{job_id}/output` | Get the output image for any job by ID |

---

## Tenant ID (optional)

All upload endpoints accept an optional `tenant_id` form field. The two `/companies/{company_id}/...` endpoints accept it as a query parameter (`?tenant_id=...`).

| Request | Storage folder |
|---|---|
| `tenant_id` + `company_id` | `storage/{tenant_id}/{company_id}/{job_type}/...` |
| `company_id` only (old website) | `storage/{company_id}/{job_type}/...` |

Usage and last-generation results are scoped the same way: without `tenant_id`, only jobs created without a tenant are returned.

---

## Typical Workflow

```
# Example: Sofa Edit
1. POST /sofa-edit              → { job_id, status: "pending" }
2. GET  /sofa-by-job/{job_id}   → returns output image (binary) once ready

# Example: Sofa Placement
1. POST /sofa-placement         → { job_id, status: "pending", shape, direction }
2. GET  /sofa-placement-by-job/{job_id}  → returns output image (binary) once ready

# Example: Floor Edit
1. POST /floor-edit             → { job_id, status: "pending", floor_type }
2. GET  /floor-by-job/{job_id}  → returns output image (binary) once ready

# Example: Measurement Extract
1. POST /measurement/analyze    → { project_id, company_id, rooms: [...] }
   (multipart: file, doc_type, project_id, company_id)
```

---

## Project Structure

```
Furnish_image/
├── main.py              # App entry point, DB init, queue worker
├── api/
│   ├── curtain.py
│   ├── sofa.py
│   ├── sofa_placement.py
│   ├── windows.py
│   ├── wall.py
│   ├── floor.py
│   ├── measurement.py   # Measurement extract endpoint
│   ├── measurement_service/
│   │   ├── extractors.py
│   │   ├── ollama_client.py
│   │   ├── prompts.py
│   │   ├── storage.py
│   │   ├── schemas/
│   │   └── postprocess/
│   ├── comfyui.py
│   ├── company_jobs.py
│   └── db.py
├── prompts/             # Prompts (path = job_type + .txt)
│   ├── curtain.txt
│   ├── sofa.txt
│   ├── wall.txt
│   ├── windows/
│   │   ├── american.txt
│   │   └── roller.txt
│   ├── floor/
│   │   ├── tiles.txt
│   │   └── wooden.txt
│   ├── sofa-placement/
│   │   ├── simple/{left,center,right}.txt
│   │   ├── lshape/{left,center,right}.txt
│   │   └── cshape.txt
│   └── measurement/
│       ├── notebook.txt
│       └── tablesheet.txt
├── workflow/            # ComfyUI workflow JSON files
├── storage/             # Uploaded & generated images / measurement uploads
└── requirements.txt
```

---

## Interactive Docs

- **Swagger UI:** `http://0.0.0.0:8000/docs`
- **ReDoc:** `http://0.0.0.0:8000/redoc`
```