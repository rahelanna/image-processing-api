from typing import Literal, Annotated

from pydantic import BaseModel, Field


class GrayscaleOperation(BaseModel):
    type: Literal["grayscale"]


class ResizeOperation(BaseModel):
    type: Literal["resize"]
    width: int = Field(ge=1, le=8000)
    height: int = Field(ge=1, le=8000)


class RotateOperation(BaseModel):
    type: Literal["rotate"]
    angle: Literal[90, 180, 270]


class CropOperation(BaseModel):
    type: Literal["crop"]
    top: int = Field(ge=0)
    left: int = Field(ge=0)
    width: int = Field(ge=1, le=8000)
    height: int = Field(ge=1, le=8000)


ProcessOperation = Annotated[
    GrayscaleOperation | ResizeOperation | RotateOperation | CropOperation,
    Field(discriminator="type"),
]


class ProcessRequest(BaseModel):
    operations: list[ProcessOperation] = Field(min_length=1)
