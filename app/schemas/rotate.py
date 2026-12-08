from typing import Literal

from pydantic import BaseModel


class RotateRequest(BaseModel):
    angle: Literal[90, 180, 270]