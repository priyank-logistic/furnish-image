from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .db import DATABASE_URL, get_max_generations, set_max_generations

router = APIRouter(tags=["Image limit"])


class GenerationLimitUpdate(BaseModel):
    max_generations: int = Field(..., ge=1)


# @router.get("/image-limit")
# def get_image_limit():
#     if not DATABASE_URL:
#         return JSONResponse(
#             status_code=500,
#             content={"status": "error", "message": "DB not configured"},
#         )
#     return JSONResponse(
#         status_code=200,
#         content={"max_generations": get_max_generations()},
#     )


# @router.put("/image-limit")
# def put_image_limit(body: GenerationLimitUpdate):
#     if not DATABASE_URL:
#         return JSONResponse(
#             status_code=500,
#             content={"status": "error", "message": "DB not configured"},
#         )
#     new_limit = set_max_generations(body.max_generations)
#     if new_limit is None:
#         return JSONResponse(
#             status_code=500,
#             content={"status": "error", "message": "Failed to update generation limit"},
#         )
#     return JSONResponse(
#         status_code=200,
#         content={
#             "max_generations": new_limit,
#             "message": "Image Limit Updated",
#         },
#     )
