from pydantic import BaseModel, Field


class Area(BaseModel):
    reference_text: str = Field(
        default="",
        description='"Door" or "Window" when full word appears left of row; else "".',
    )
    measurement_unit: str = Field(
        default="",
        description='Page unit: "ft", "m", or "in" from headers or marks on values.',
    )
    width: str = ""
    height: str = ""
    quantity: int = 1
    note: str = Field(
        default="",
        description='Single letter S or N from (S)/(N) on row; "" if none. Never a placeholder.',
    )


class Room(BaseModel):
    area_name: str
    areas: list[Area]


class OutputSheet(BaseModel):
    rooms: list[Room]


class TableRow(BaseModel):
    area_name: str = Field(
        description="Copy the Area Name cell of THIS row exactly. Do not reuse a nearby row's name."
    )
    reference_text: str = ""
    measurement_unit: str = ""
    width: str = ""
    height: str = ""
    quantity: int = Field(
        default=1,
        description="Full Qty cell as a whole number (1, 10, 115, 999). Copy every digit.",
    )
    note: str = Field(
        default="",
        description="Full Remark cell text (e.g. Slider, Square, Glass). Words stay whole — not single letters.",
    )


class TableRows(BaseModel):
    rows: list[TableRow]
