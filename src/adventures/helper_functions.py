import base64
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4
from flask import current_app, url_for
from PIL import Image, ImageOps, UnidentifiedImageError


def delete_saved_image(image_url: str, used_for: str = "Personas") -> None:
    """Delete an application-managed image without accepting arbitrary paths."""

    if not image_url:
        return
    location = "adventures" if used_for == "Adventures" else "personas"
    static_url_path = (current_app.static_url_path or "/static").rstrip("/")
    expected_prefix = f"{static_url_path}/images/{location}/"
    image_path = urlparse(image_url).path
    if not image_path.startswith(expected_prefix):
        raise ValueError("Image is not stored in the managed image folder")

    filename = image_path.removeprefix(expected_prefix)
    if not filename or Path(filename).name != filename:
        raise ValueError("Image path is invalid")

    static_root = current_app.static_folder
    if static_root is None:
        raise RuntimeError("This Flask app has no static folder configured")
    image_folder = (Path(static_root).resolve() / "images" / location).resolve()
    file_path = (image_folder / filename).resolve()
    if file_path.parent != image_folder:
        raise ValueError("Image path leaves the managed image folder")
    file_path.unlink(missing_ok=True)

def save_as_image(image_data: str, used_for:str="Personas" ) -> str:
    """
    Convert a Base64 JPEG image into a file.

    Returns the relative path to the saved image.
    """

    # Separate the metadata from the actual image data
    if not "," in image_data:
        raise ValueError("Expected a Base64-encoded JPEG image")

    header, encoded_image = image_data.split(",", 1)

    if header != "data:image/jpeg;base64":
        raise ValueError("Expected a Base64-encoded JPEG image")

    # Decode Base64 into binary image data
    image_bytes = base64.b64decode(
        encoded_image,
        validate=True
    )
    if not image_bytes or len(image_bytes) > 20 * 1024 * 1024:
        raise ValueError("Expected a valid JPEG image under 20 MB")
    try:
        with Image.open(BytesIO(image_bytes)) as uploaded:
            if uploaded.format != "JPEG":
                raise ValueError("Expected a valid JPEG image")
            uploaded.verify()
        with Image.open(BytesIO(image_bytes)) as uploaded:
            width, height = uploaded.size
            if width < 32 or height < 32 or width > 4096 or height > 4096:
                raise ValueError(
                    "Expected a valid JPEG image between 32 and 4096 pixels per side"
                )
            uploaded = ImageOps.exif_transpose(uploaded).convert("RGB")
            normalized = BytesIO()
            uploaded.save(
                normalized,
                format="JPEG",
                quality=90,
                optimize=True,
            )
            image_bytes = normalized.getvalue()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Expected a valid JPEG image") from exc
    if used_for == "Adventures":
        location = "adventures"
    else:
        location = "personas"
    # Determine the destination folder
    # static_folder = (
    #     Path(__file__).resolve().parent
    #     / ".."
    #     / ".."
    #     / "static"
    #     / "images"
    #     / location
    # )
    static_root = current_app.static_folder
    if static_root is None:
        raise RuntimeError("This Flask app has no static folder configured")
    static_folder = Path(static_root).resolve() / "images" / location
    static_folder.mkdir(parents=True, exist_ok=True)

    # Generate a unique filename
    filename = f"{uuid4().hex}.jpg"

    # Write the binary image to disk
    image_path = static_folder / filename
    image_path.write_bytes(image_bytes)
    file_path = str(image_path)
    # Return the path relative to Flask's static folder
    file_path=url_for(
        "static",
        filename=f"images/{location}/{filename}")
    return file_path
