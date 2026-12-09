import io
from io import BytesIO
from typing import BinaryIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from uuid import UUID

from app.main import app
import app.api.images as images_module
from app.models import processed_image
from app.models.image import Image as ImageModel
from app.models.processed_image import ProcessedImage

client = TestClient(app)

@pytest.mark.parametrize(
    "file_name, mime_type",
    [
        ("example.txt", "text/plain"),
        ("document.pdf", "application/pdf"),
    ],

)
def test_upload_unsupported_file_type(file_name: str, mime_type: str) -> None:
    response = client.post(
        "/images",
        files={"file": (file_name, b"Hello world", mime_type)},
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Unsupported file type"}


def test_upload_invalid_image() -> None:
    response = client.post(
        "/images",
        files={"file": ("fake.jpg", b"Hello world", "image/jpeg")},
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid image file"}


def test_upload_valid_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert response.status_code == 201
    payload = response.json()
    stored_file = tmp_path / payload["stored_filename"]
    assert payload["original_filename"] == "test.png"
    assert payload["stored_filename"].endswith(".png")
    assert payload["metadata"]["width"] == 10
    assert payload["metadata"]["height"] == 10
    assert payload["metadata"]["format"] == "PNG"
    assert stored_file.exists()
    assert "id" in payload
    assert payload["metadata"]["file_size"] > 0

    with Session(test_database) as session:
        stored_image = session.get(ImageModel, UUID(payload["id"]))

        assert stored_image is not None
        assert stored_image.original_filename == "test.png"
        assert stored_image.width == 10
        assert stored_image.height == 10


def test_upload_metadata_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_metadata(image_path: Path) -> dict:
        raise ValueError("Simulated metadata failure")
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(images_module, "extract_metadata", failing_metadata)

    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    response = client.post(
        "/images",
        files= {"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert response.status_code == 500
    payload = response.json()
    assert payload == {"detail": "Failed to extract image metadata"}
    assert list(tmp_path.iterdir()) == []


def test_upload_storage_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_mkdir = Path.mkdir
    def failing_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        if self == tmp_path:
            raise PermissionError("Simulated mkdir permission denied")
        original_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(Path, "mkdir", failing_mkdir)

    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert response.status_code == 500
    payload = response.json()
    assert payload == {"detail": "Failed to save image"}
    assert list(tmp_path.iterdir()) == []


def test_upload_partial_write_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_copyfileobj(
            source: BinaryIO,
            destination: BinaryIO,
            length: int = 0,
    ) -> None:
        destination.write(b"partial data")
        raise OSError("Simulated disk write failure")

    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(images_module.shutil, "copyfileobj", failing_copyfileobj)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert response.status_code == 500
    payload = response.json()
    assert payload == {"detail": "Failed to save image"}
    assert list(tmp_path.iterdir()) == []


def test_upload_database_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_commit(self: Session) -> None:
        raise SQLAlchemyError("Simulated database failure")
    monkeypatch.setattr(Session, "commit", failing_commit)
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert response.status_code == 500
    payload = response.json()
    assert payload == {"detail": "Failed to save image record"}
    assert list(tmp_path.iterdir()) == []


def test_get_images(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201

    get_response = client.get("/images")
    assert get_response.status_code == 200
    images = get_response.json()
    assert len(images) == 1
    assert images[0]["original_filename"] == "test.png"
    assert images[0]["width"] == 10
    assert images[0]["height"] == 10
    assert images[0]["id"] == post_response.json()["id"]


def test_get_image_by_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    image_id = post_response.json()["id"]
    assert post_response.status_code == 201


    get_response = client.get(f"/images/{image_id}")
    assert get_response.status_code == 200
    image_data = get_response.json()
    assert image_data["id"] == image_id
    assert image_data["original_filename"] == "test.png"
    assert image_data["width"] == 10
    assert image_data["height"] == 10


def test_get_image_not_found() -> None:
    response = client.get("/images/00000000-0000-4000-8000-000000000000")
    assert response.status_code == 404
    assert response.json() == {"detail": "Image not found"}


def test_get_invalid_uuid() -> None:
    response = client.get("/images/456")
    assert response.status_code == 422
    assert "detail" in response.json()


def test_delete_image(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    test_database: Engine
) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert post_response.status_code == 201
    image_data = post_response.json()
    image_id = image_data["id"]
    stored_file = originals_dir / image_data["stored_filename"]
    assert stored_file.exists()

    resize_response_0 = client.post(
        f"/images/{image_id}/resize",
        json={"width": 50, "height": 50},
    )
    assert resize_response_0.status_code == 201
    resized_image_0 = processed_dir / resize_response_0.json()["stored_filename"]
    assert resized_image_0.exists()

    resized_respond_1 = client.post(
        f"/images/{image_id}/resize",
        json={"width": 25, "height": 25},
    )
    assert resized_respond_1.status_code == 201
    resized_image_1 = processed_dir / resized_respond_1.json()["stored_filename"]
    assert resized_image_1.exists()

    resized_id_0 = resize_response_0.json()["id"]
    resized_id_1 = resized_respond_1.json()["id"]

    delete_response = client.delete(f"/images/{image_id}")
    assert delete_response.status_code == 204
    assert delete_response.content == b""
    assert list(originals_dir.iterdir()) == []
    assert list(processed_dir.iterdir()) == []

    get_response = client.get(f"/images/{image_id}")
    assert get_response.status_code == 404
    assert get_response.json() == {"detail": "Image not found"}

    with Session(test_database) as session:
        assert session.get(ProcessedImage, UUID(resized_id_0)) is None
        assert session.get(ProcessedImage, UUID(resized_id_1)) is None


def test_delete_image_without_processed_images(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]
    delete_response = client.delete(f"/images/{image_id}")
    assert delete_response.status_code == 204
    assert list(tmp_path.iterdir()) == []
    get_response = client.get(f"/images/{image_id}")
    assert get_response.status_code == 404
    assert delete_response.content == b""

@pytest.mark.parametrize(
    "endpoint, expected_detail",
    [
        (
            "/images/00000000-0000-4000-8000-000000000000",
            "Image not found",
        ),
        (
            "/images/processed/00000000-0000-4000-8000-000000000000",
            "Processed image not found",
        ),
    ],
)
def test_delete_image_not_found(endpoint: str, expected_detail: str) -> None:
    response = client.delete(endpoint)

    assert response.status_code == 404
    assert response.json() == {"detail": expected_detail}


def test_delete_image_database_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(images_module, "STORAGE_DIR", tmp_path)
    image = Image.new("RGB", (10, 10), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    image_data = post_response.json()
    image_id = image_data["id"]
    stored_file = tmp_path / image_data["stored_filename"]

    assert stored_file.exists()

    def failing_commit(self: Session) -> None:
        raise SQLAlchemyError("Simulated database failure")

    monkeypatch.setattr(Session, "commit", failing_commit)
    response = client.delete(f"/images/{image_id}")
    assert response.status_code == 500
    assert response.json() == {"detail": "Failed to delete image record"}
    assert stored_file.exists()
    assert list(tmp_path.iterdir()) == [stored_file]

    get_response = client.get(f"/images/{image_id}")
    assert get_response.status_code == 200


@pytest.mark.parametrize(
    "operation, payload",
    [
        ("resize", {"width": 50, "height": 30}),
        ("rotate", {"angle": 90}),
        ("grayscale", None),
        ("crop", {"left": 10, "top": 5, "width": 40, "height": 30}),
    ]
)
def test_process_image(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    test_database: Engine,
    operation: str,
    payload: dict[str, int] | None,
) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (100, 60), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    source_image_id = post_response.json()["id"]
    stored_filename = post_response.json()["stored_filename"]
    original_file = originals_dir / stored_filename

    processed_response = client.post(
        f"/images/{source_image_id}/{operation}",
        json=payload,
    )
    assert processed_response.status_code == 201
    processed_data = processed_response.json()
    processed_image_id = processed_data["id"]

    processed_data = processed_response.json()
    processed_image_id = processed_data["id"]

    expected_operations = [
        {
            "type": operation,
            **(payload or {}),
        }
    ]

    assert processed_data["operations"] == expected_operations

    processed_file = processed_dir / processed_data["stored_filename"]

    assert processed_file.exists()

    with Image.open(processed_file) as processed_image:
        if operation == "resize":
            assert processed_image.size == (50, 30)
        if operation == "rotate":
            assert processed_image.size == (60, 100)
        if operation == "grayscale":
            assert processed_image.size == (100, 60)
            assert processed_image.mode == "L"
        elif operation == "crop":
            assert processed_image.size == (40, 30)

    assert processed_data["source_image_id"] == source_image_id

    with Session(test_database) as session:
        processed_record = session.get(ProcessedImage, UUID(processed_image_id))

        assert processed_record is not None
        assert processed_record.source_image_id == UUID(source_image_id)
        if operation == "resize":
            assert processed_record.width == 50
            assert processed_record.height == 30
        if operation == "rotate":
            assert processed_record.width == 60
            assert processed_record.height == 100
        elif operation == "crop":
            assert processed_record.width == 40
            assert processed_record.height == 30

    assert original_file.exists()

    with Image.open(original_file) as original_image:
        assert original_image.size == (100, 60)

@pytest.mark.parametrize(
    "operation, payload",
    [
        ("resize", {"width": 50, "height": 30}),
        ("rotate", {"angle": 90}),
        ("grayscale", None),
        ("crop", {"left": 10, "top": 5, "width": 40, "height": 30})
    ]
)
def test_processing_image_not_found(operation:str, payload: dict[str, int] | None) -> None:
    response = client.post(
        f"/images/00000000-0000-4000-8000-000000000000/{operation}",
        json=payload

    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Image not found"}


@pytest.mark.parametrize(
    "width, height",
    [
        (0, 100),
        (100, -5),
        (8001, 100),
        (100, 8001),
    ],
)
def test_resize_image_invalid_dimensions(width: int, height: int) -> None:
    post_response = client.post(
        "/images/00000000-0000-4000-8000-000000000000/resize",
        json= {"width": width, "height": height}
    )
    assert post_response.status_code == 422
    assert "detail" in post_response.json()


def test_rotate_image_invalid_angle() -> None:
    post_response = client.post(
        "/images/00000000-0000-4000-8000-000000000000/rotate",
        json={"angle": -90}
    )
    assert post_response.status_code == 422
    assert "detail" in post_response.json()


def test_crop_image_out_of_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (100, 60), color="red")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")}
    )
    assert post_response.status_code == 201
    source_image_id = post_response.json()["id"]
    stored_filename = post_response.json()["stored_filename"]
    original_file = originals_dir / stored_filename
    assert original_file.exists()

    crop_response = client.post(
        f"/images/{source_image_id}/crop",
         json={"left": 80, "top": 10, "width": 40, "height": 30}
    )

    assert crop_response.status_code == 422
    assert crop_response.json() == {"detail": "Crop area exceeds image boundaries"}
    assert not any(processed_dir.iterdir())




@pytest.mark.parametrize(
    "operation, payload",
    [
        ("resize", {"width": 50, "height": 30}),
        ("rotate", {"angle": 90}),
        ("grayscale", None),
        ("crop", {"left": 10, "top": 5, "width": 40, "height": 30})
    ]
)
def test_process_image_database_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    payload: dict[str, int] | None,
) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]
    stored_file = originals_dir / post_response.json()["stored_filename"]

    def failing_commit(self: Session) -> None:
        raise SQLAlchemyError("Simulated database failure")
    monkeypatch.setattr(Session, "commit", failing_commit)

    resized_response = client.post(
        f"/images/{image_id}/{operation}",
        json=payload,
    )
    assert resized_response.status_code == 500
    assert resized_response.json() == {"detail": "Failed to save processed image record"}
    assert list(processed_dir.iterdir()) == []
    assert stored_file.exists()


def test_download_processed_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")}
    )
    assert post_response.status_code == 201
    image_data = post_response.json()
    image_id = image_data["id"]
    stored_file = originals_dir / image_data["stored_filename"]
    assert stored_file.exists()

    processed_image_response = client.post(f"/images/{image_id}/grayscale")
    assert processed_image_response.status_code == 201
    processed_image_data = processed_image_response.json()
    processed_image_id = processed_image_data["id"]
    processed_file = processed_dir / processed_image_data["stored_filename"]
    assert processed_file.exists()


    download_response = client.get(f"/images/processed/{processed_image_id}/download")
    assert download_response.status_code == 200
    assert download_response.headers["content-type"] == "image/png"

    downloaded_buffer = BytesIO(download_response.content)

    with Image.open(downloaded_buffer) as downloaded_image:
        assert downloaded_image.size == (100, 100)
        assert downloaded_image.mode == "L"


def test_download_processed_image_not_found() -> None:
    get_response = client.get(f"/images/processed/00000000-0000-4000-8000-000000000000/download")

    assert get_response.status_code == 404
    assert get_response.json() == {"detail": "Processed image not found"}


def test_download_processed_image_file_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]
    stored_file = originals_dir / post_response.json()["stored_filename"]
    assert stored_file.exists()

    processed_image_response = client.post(f"/images/{image_id}/grayscale")
    assert processed_image_response.status_code == 201
    processed_image_id = processed_image_response.json()["id"]
    stored_processed_file = processed_dir / processed_image_response.json()["stored_filename"]
    assert stored_processed_file.exists()

    stored_processed_file.unlink()

    download_response = client.get(f"/images/processed/{processed_image_id}/download")
    assert download_response.status_code == 404
    assert download_response.json() == {"detail": "Processed image file not found"}


def test_download_original_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    originals_dir = tmp_path / "originals"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]

    get_response = client.get(f"/images/{image_id}/download")
    assert get_response.status_code == 200
    assert get_response.headers["content-type"] == "image/png"

    download_buffer = BytesIO(get_response.content)
    with Image.open(download_buffer) as downloaded_image:
        assert downloaded_image.size == (100, 100)
        assert downloaded_image.mode == "RGB"


def test_download_original_image_not_found() -> None:
    get_response = client.get("/images/00000000-0000-4000-8000-000000000000/download")
    assert get_response.status_code == 404
    assert get_response.json() == {"detail": "Image not found"}


def test_download_original_image_file_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    originals_dir = tmp_path / "originals"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]
    stored_file = originals_dir / post_response.json()["stored_filename"]
    assert stored_file.exists()
    stored_file.unlink()

    get_response = client.get(f"/images/{image_id}/download")
    assert get_response.status_code == 404
    assert get_response.json() == {"detail": "Original image file not found"}


def test_list_processed_images(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    image_id = post_response.json()["id"]
    stored_file = originals_dir / post_response.json()["stored_filename"]
    assert stored_file.exists()

    empty_response = client.get(f"/images/{image_id}/processed")
    assert empty_response.status_code == 200
    assert empty_response.json() == []

    grayscale_response = client.post(f"/images/{image_id}/grayscale")
    assert grayscale_response.status_code == 201
    stored_grayscale_file = processed_dir / grayscale_response.json()["stored_filename"]
    assert stored_grayscale_file.exists()

    resize_response = client.post(
        f"/images/{image_id}/resize",
        json={"width": 50, "height": 50},
    )
    assert resize_response.status_code == 201
    stored_resized_file = processed_dir / resize_response.json()["stored_filename"]
    assert stored_resized_file.exists()

    list_response = client.get(f"/images/{image_id}/processed")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 2

    list_processed_images = list_response.json()
    returned_ids = {record["id"] for record in list_processed_images}
    expected_ids = {
        grayscale_response.json()["id"],
        resize_response.json()["id"],
    }
    assert returned_ids == expected_ids


def test_list_processed_images_not_found() -> None:
    get_response = client.get("/images/00000000-0000-4000-8000-000000000000/processed")
    assert get_response.status_code == 404
    assert get_response.json() == {"detail": "Image not found"}


def test_process_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    source_image_id = post_response.json()["id"]
    stored_filename = post_response.json()["stored_filename"]
    original_file = originals_dir / stored_filename
    assert original_file.exists()

    process_response = client.post(
        f"/images/{source_image_id}/process",
        json={
            "operations": [
                {"type": "crop", "left": 10, "top": 5, "width": 40, "height": 30},
                {"type": "resize", "width": 20, "height": 15},
                {"type": "grayscale"},
            ]
        }
    )

    assert process_response.status_code == 201
    process_data = process_response.json()
    process_file = processed_dir / process_data["stored_filename"]
    assert process_file.exists()

    assert process_data["operations"] == [
        {
            "type": "crop",
            "left": 10,
            "top": 5,
            "width": 40,
            "height": 30,
        },
        {
            "type": "resize",
            "width": 20,
            "height": 15,
        },
        {
            "type": "grayscale",
        },
    ]

    assert process_data["width"] == 20
    assert process_data["height"] == 15
    with Image.open(process_file) as process_image:
        assert process_image.mode == "L"
        assert process_image.size == (20, 15)


def test_process_pipeline_out_of_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)
    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )
    assert post_response.status_code == 201
    source_image_id = post_response.json()["id"]
    stored_filename = post_response.json()["stored_filename"]
    original_file = originals_dir / stored_filename
    assert original_file.exists()

    process_response = client.post(
        f"/images/{source_image_id}/process",
        json={
            "operations": [
                {"type": "resize", "width": 20, "height": 20},
                {"type": "crop", "left": 10, "top": 0, "width": 15, "height": 10},
            ]
        }
    )
    assert process_response.status_code == 422
    assert process_response.json() == {"detail": "Crop area exceeds image boundaries"}
    assert original_file.exists()
    assert not any(processed_dir.iterdir())

@pytest.mark.parametrize(
    "operations",
[
    [],
    [{"type": "blur"}],
    [{"type": "resize", "width": 100}]
])
def test_process_pipeline_invalid_operations(operations: list[dict]) -> None:
    response = client.post(
        "/images/00000000-0000-4000-8000-000000000000/process",
        json={"operations": operations},
    )

    assert response.status_code == 422


def test_delete_processed_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, test_database: Engine) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert post_response.status_code == 201
    image_data = post_response.json()
    image_id = image_data["id"]
    stored_file = originals_dir / image_data["stored_filename"]
    assert stored_file.exists()

    grayscale_response = client.post(
        f"/images/{image_id}/grayscale")

    assert grayscale_response.status_code == 201
    grayscale_file = processed_dir / grayscale_response.json()["stored_filename"]
    grayscale_id = grayscale_response.json()["id"]
    assert grayscale_file.exists()

    resize_response = client.post(
        f"/images/{image_id}/resize",
        json={"width": 50, "height": 50},
    )
    assert resize_response.status_code == 201
    resized_id = resize_response.json()["id"]
    resized_file = processed_dir / resize_response.json()["stored_filename"]
    assert resized_file.exists()

    delete_response = client.delete(f"/images/processed/{grayscale_id}")
    assert delete_response.status_code == 204
    assert not grayscale_file.exists()
    assert resized_file.exists()
    assert stored_file.exists()

    list_response = client.get(f"/images/{image_id}/processed")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1
    assert list_response.json()[0]["id"] == resized_id


def test_delete_processed_image_database_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    originals_dir = tmp_path / "originals"
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(images_module, "STORAGE_DIR", originals_dir)
    monkeypatch.setattr(images_module, "PROCESSED_DIR", processed_dir)

    image = Image.new("RGB", (100, 100), color="red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    post_response = client.post(
        "/images",
        files={"file": ("test.png", buffer.getvalue(), "image/png")},
    )

    assert post_response.status_code == 201
    image_data = post_response.json()
    image_id = image_data["id"]
    stored_file = originals_dir / image_data["stored_filename"]
    assert stored_file.exists()

    grayscale_response = client.post(
        f"/images/{image_id}/grayscale")

    assert grayscale_response.status_code == 201
    grayscale_file = processed_dir / grayscale_response.json()["stored_filename"]
    grayscale_id = grayscale_response.json()["id"]
    assert grayscale_file.exists()

    def failing_commit(self: Session) -> None:
        raise SQLAlchemyError("Simulated database failure")

    monkeypatch.setattr(Session, "commit", failing_commit)
    delete_response = client.delete(f"/images/processed/{grayscale_id}")
    assert delete_response.status_code == 500
    assert delete_response.json() == {"detail": "Failed to delete processed image"}
    assert stored_file.exists()
    assert grayscale_file.exists()

    temporary_file = grayscale_file.with_name(
        grayscale_file.name + ".deleting"
    )

    assert not temporary_file.exists()

    get_response = client.get(f"/images/{image_id}/processed")
    assert get_response.status_code == 200
    assert len(get_response.json()) == 1
    assert get_response.json()[0]["id"] == grayscale_id
