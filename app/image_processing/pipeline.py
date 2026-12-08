from pathlib import Path
from app.schemas.process import ProcessOperation

from PIL import Image


def process_pipeline(image_path: Path, output_path: Path, operations: list[ProcessOperation]) -> tuple[int, int]:
    with Image.open(image_path) as image:
        image_format = image.format

        for operation in operations:
            if operation.type == "grayscale":
                image = image.convert("L")
            elif operation.type == "resize":
                image = image.resize(
                    (operation.width, operation.height),
                    resample=Image.Resampling.LANCZOS,
                )
            elif operation.type == "rotate":
                image = image.rotate(
                    operation.angle, expand=True
                )
            elif operation.type == "crop":
                right = operation.left + operation.width
                bottom = operation.top + operation.height

                if right > image.width or bottom > image.height:
                    raise ValueError("Crop area exceeds image boundaries")

                image = image.crop((
                    operation.left,
                    operation.top,
                    right,
                    bottom,
                ))
        image.save(output_path, format=image_format)
        return image.width, image.height
