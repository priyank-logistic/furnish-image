from pydantic import BaseModel, Field


class NotebookArea(BaseModel):
    reference_text: str = Field(
        description='"Door" or "Window" when row has that label; required field, use "" if none.',
    )
    measurement_unit: str = Field(
        description='Required. "ft", "m", or "in" from page headers or marks on values.',
    )
    first: str = Field(
        description="LEFT measurement on row (before x), or W:/WIDTH: value. Copy exactly.",
    )
    second: str = Field(
        description="RIGHT measurement (after x), or H:/HEIGHT: value. Copy exactly.",
    )
    quantity: int = 1
    note: str = Field(
        default="",
        description='Single letter S or N from (S)/(N) on row; "" if none.',
    )


class NotebookRoom(BaseModel):
    area_name: str
    left_header: str = Field(
        description='Left column header above rows, e.g. "Height (ft)", "w(ft)", "Widths".',
    )
    right_header: str = Field(
        description='Right column header above rows, e.g. "Width (ft)", "H(ft)", "Heights".',
    )
    areas: list[NotebookArea]


class NotebookSheet(BaseModel):
    rooms: list[NotebookRoom]
