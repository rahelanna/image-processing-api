# Image Processing API

A RESTful image processing API built with Python, FastAPI, Pillow, and PostgreSQL.

The application provides a backend for uploading, transforming, retrieving, and managing images. It supports individual image transformations as well as multi-step processing pipelines.

All processing is **non-destructive**: original images are preserved, and transformed versions are stored separately.

## Features

### Image Upload and Management

- Upload JPEG, PNG, and WebP images.
- Validate file types and image contents.
- Enforce a maximum upload size of 25 MiB.
- Extract and store image metadata.
- List and retrieve uploaded images.
- Download original images.
- Delete original images and their associated processed versions.

### Image Processing

- **Resize:** Resize images to specified dimensions.
- **Rotate:** Rotate images by 90, 180, or 270 degrees.
- **Crop:** Extract a rectangular region from an image.
- **Grayscale:** Convert images to grayscale.
- **Processing Pipeline:** Apply multiple transformations sequentially in a single request.

Each processed image is saved as a separate file and linked to its original image.

### Processed Image Management

- List processed versions of an original image.
- Download processed images.
- Delete individual processed versions without removing the original.
- Store image dimensions, format, file size, and creation timestamp.
- Track the processing operations and parameters used to generate each version.

### Reliability

- Database-backed image metadata.
- SQLAlchemy transactions.
- Cleanup of generated files when processing or database operations fail.
- File restoration attempts when deletion transactions fail.
- Automated API tests using pytest.
- Database schema migrations using Alembic.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python 3.13 | Programming language |
| FastAPI | REST API framework |
| Pillow | Image processing and metadata extraction |
| PostgreSQL | Relational database |
| SQLAlchemy | Database ORM |
| Pydantic | Request validation and response serialization |
| Alembic | Database migrations |
| pytest | Automated testing |
| Docker | Application containerization |
| Docker Compose | Container configuration and orchestration |
| Uvicorn | ASGI application server |

## Getting Started

The application can run locally using Python or inside a Docker container.

A PostgreSQL database is required in both cases.

### Prerequisites

For local development:

- Python 3.13
- PostgreSQL
- Git

For containerized execution:

- Docker Desktop or Docker Engine with Docker Compose
- An accessible PostgreSQL database

### 1. Clone the Repository

```bash
git clone https://github.com/rahelanna/image-processing-api.git
cd image-processing-api
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and configure the database connection.

Example:

```dotenv
DATABASE_URL=postgresql+psycopg://username:password@localhost:5432/image_processing
DOCKER_DATABASE_URL=postgresql+psycopg://username:password@host.docker.internal:5432/image_processing
STORAGE_ROOT=storage
```

**Environment variables:**

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URL for local execution |
| `DOCKER_DATABASE_URL` | PostgreSQL connection URL used by Docker Compose |
| `STORAGE_ROOT` | Root directory for original and processed image files |

The `DOCKER_DATABASE_URL` variable is used by Docker Compose to override `DATABASE_URL` inside the container.

`host.docker.internal` allows Docker Desktop containers to connect to a PostgreSQL server running on the host computer.

For other environments, configure the hostname according to the network location of the PostgreSQL server.

**Never commit `.env` files or real database credentials to version control.**

## Running with Docker Compose

Docker Compose builds the API image, applies pending database migrations, and starts the application.

The configuration uses an external PostgreSQL instance and a persistent Docker volume for image storage.

### 1. Create the Storage Volume

Before the first startup, create the named Docker volume:

```bash
docker volume create image-processing-storage
```

The volume stores original and processed image files independently of the application container.

### 2. Build and Start the Application

```bash
docker compose up --build -d
```

Docker Compose performs the following steps:

1. Builds the application image.
2. Runs the Alembic migration service.
3. Waits for the migrations to complete successfully.
4. Starts the FastAPI application.
5. Mounts the persistent image storage volume.

The API is available at:

- **API documentation:** http://localhost:8000/docs
- **OpenAPI specification:** http://localhost:8000/openapi.json

The Compose configuration binds the API to `127.0.0.1:8000`, limiting access to the local computer.

### Useful Docker Commands

Check container status:

```bash
docker compose ps -a
```

View API logs:

```bash
docker compose logs -f api
```

Stop and remove the Compose containers:

```bash
docker compose down
```

Start the application again:

```bash
docker compose up -d
```

Rebuild after source code changes:

```bash
docker compose up --build -d
```

Check the database migration version:

```bash
docker compose exec api alembic current
```

Apply pending migrations manually:

```bash
docker compose exec api alembic upgrade head
```

### Persistent Image Storage

Uploaded and processed images are stored in the external Docker volume:

`image-processing-storage`

The volume is mounted inside the container at:

`/app/storage`

Removing or rebuilding the application container does not delete the files stored in this volume.

The PostgreSQL database is managed separately and is not included in the Docker Compose configuration.

**Note:** Docker volumes provide persistent storage, but they are not a substitute for backups.

## Running Locally

### 1. Create a Virtual Environment

On Windows:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

### 3. Configure PostgreSQL

Ensure that PostgreSQL is running, create the application database, and configure `DATABASE_URL` in the `.env` file.

### 4. Apply Database Migrations

```bash
python -m alembic upgrade head
```

### 5. Start the API

```bash
python -m uvicorn app.main:app --reload
```

Open http://localhost:8000/docs to explore the API using Swagger UI.

## API Endpoints

### Original Images

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/images` | Upload an image |
| `GET` | `/images` | List uploaded images |
| `GET` | `/images/{image_id}` | Retrieve image metadata |
| `GET` | `/images/{image_id}/download` | Download an original image |
| `DELETE` | `/images/{image_id}` | Delete an original image and its processed versions |

### Image Processing

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/images/{image_id}/resize` | Resize an image |
| `POST` | `/images/{image_id}/rotate` | Rotate an image |
| `POST` | `/images/{image_id}/crop` | Crop an image |
| `POST` | `/images/{image_id}/grayscale` | Convert an image to grayscale |
| `POST` | `/images/{image_id}/process` | Execute a multi-step processing pipeline |

### Processed Images

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/images/{image_id}/processed` | List processed versions of an image |
| `GET` | `/images/processed/{processed_id}/download` | Download a processed image |
| `DELETE` | `/images/processed/{processed_id}` | Delete an individual processed image |

## Usage Examples

### Upload an Image

**Endpoint**

`POST /images`

**Content type**

`multipart/form-data`

**Form field**

`file`

Example using cURL:

```bash
curl -X POST http://localhost:8000/images \
  -F "file=@example.png"
```

The API validates the uploaded file and returns its identifier, stored filename, and image metadata.

The returned image identifier is used in subsequent requests.

### Resize an Image

**Endpoint**

`POST /images/{image_id}/resize`

**Request body**

```json
{
  "width": 800,
  "height": 600
}
```

The API creates a new processed image with the requested dimensions, preserving the original file.

### Rotate an Image

**Endpoint**

`POST /images/{image_id}/rotate`

**Request body**

```json
{
  "angle": 90
}
```

Supported rotation angles are 90, 180, and 270 degrees.

### Crop an Image

**Endpoint**

`POST /images/{image_id}/crop`

**Request body**

```json
{
  "left": 10,
  "top": 20,
  "width": 400,
  "height": 300
}
```

The crop region must remain within the current image boundaries.

### Convert an Image to Grayscale

**Endpoint**

`POST /images/{image_id}/grayscale`

No request body is required.

The API creates a grayscale version while preserving the original image.

### Execute a Processing Pipeline

**Endpoint**

`POST /images/{image_id}/process`

**Request body**

```json
{
  "operations": [
    {
      "type": "crop",
      "left": 10,
      "top": 5,
      "width": 400,
      "height": 300
    },
    {
      "type": "resize",
      "width": 200,
      "height": 150
    },
    {
      "type": "grayscale"
    }
  ]
}
```

Operations are executed sequentially in the order provided.

Each operation receives the result of the previous operation.

For example, the request above:

1. Crops the original image.
2. Resizes the cropped image to 200 × 150 pixels.
3. Converts the resized image to grayscale.

The final result is saved as a separate processed image.

### Processing History

Processed image records include the operations used to generate them.

For example:

```json
{
  "operations": [
    {
      "type": "resize",
      "width": 800,
      "height": 600
    },
    {
      "type": "grayscale"
    }
  ]
}
```

This information makes it possible to inspect which transformations and parameters were applied to a processed image.

## Image Storage

The application separates original and processed files into two directories:

```text
storage/
├── originals/
└── processed/
```

Uploaded images receive generated filenames to avoid collisions.

Processed images also receive unique identifiers and remain associated with their original image through database records.

The original file is not overwritten during image processing.

The storage root can be customized using the `STORAGE_ROOT` environment variable.

## Database Migrations

Database schema changes are managed using Alembic.

Generate a migration after modifying the SQLAlchemy models:

```bash
python -m alembic revision --autogenerate -m "describe migration"
```

Review the generated migration before applying it.

Apply pending migrations:

```bash
python -m alembic upgrade head
```

Check the current revision:

```bash
python -m alembic current
```

When using Docker Compose, pending migrations are applied automatically before the API service starts.

## Testing

The project uses pytest for automated testing.

Run the complete test suite:

```bash
python -m pytest -v
```

The tests cover:

- Image uploads and validation.
- File size and format restrictions.
- Image metadata retrieval.
- Individual image transformations.
- Multi-step processing pipelines.
- Processing parameter validation.
- Original and processed image downloads.
- Image listing and deletion.
- Processing history.
- Database and filesystem failure handling.
- Cleanup and rollback behavior.

Tests use an isolated SQLite database in memory and temporary directories for file storage.

This keeps tests independent from the configured PostgreSQL database and avoids modifying actual uploaded files.

## API Documentation

FastAPI automatically generates interactive documentation from the application's routes and Pydantic schemas.

Once the application is running, visit:

**http://localhost:8000/docs**

The Swagger UI provides a way to inspect endpoints, review request schemas, and execute API requests directly from the browser.

## Current Scope

This project currently focuses on image storage, metadata management, non-destructive image transformations, and multi-step processing.

Potential future extensions include configurable image compression, format conversion, additional image filters, and deployment to a hosted environment.

These extensions are not part of the current implementation.

## License

No license has been specified for this project.