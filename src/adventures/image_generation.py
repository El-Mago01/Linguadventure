"""AI image generation for canonical persona portraits and adventure posters."""

from __future__ import annotations

import base64
from io import BytesIO
from typing import Any, Protocol, Sequence

from PIL import Image, ImageOps, UnidentifiedImageError


PERSONA_SIZE = "1024x1536"
POSTER_SIZE = "1536x1024"
MAX_OUTPUT_BYTES = 20 * 1024 * 1024
MAX_POSTER_REFERENCES = 4


class ImageGenerationError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "image_generation_failed",
        retryable: bool = False,
        status_code: int = 502,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.status_code = status_code


class ImageGateway(Protocol):
    def generate(self, **request: Any) -> str: ...

    def edit(self, **request: Any) -> str: ...


class OpenAIImageGateway:
    """Thin OpenAI boundary that returns only the generated base64 payload."""

    def __init__(self, client: Any) -> None:
        self.client = client

    @classmethod
    def create(cls, *, timeout: float = 120.0) -> "OpenAIImageGateway":
        from openai import OpenAI

        return cls(OpenAI(timeout=timeout, max_retries=1))

    @staticmethod
    def _base64_from_response(response: Any) -> str:
        data = getattr(response, "data", None)
        encoded = getattr(data[0], "b64_json", None) if data else None
        if not encoded:
            raise ImageGenerationError(
                "The image provider returned no image.",
                code="empty_image_output",
                retryable=True,
            )
        return encoded

    def generate(self, **request: Any) -> str:
        try:
            response = self.client.images.generate(**request)
        except Exception as exc:  # provider exceptions are normalized here
            raise _provider_error(exc) from exc
        return self._base64_from_response(response)

    def edit(self, **request: Any) -> str:
        images = request.pop("images")
        # The edit endpoint applies provider safety checks automatically but
        # does not accept the generation endpoint's moderation parameter.
        request.pop("moderation", None)
        try:
            response = self.client.images.edit(image=images, **request)
        except Exception as exc:  # provider exceptions are normalized here
            raise _provider_error(exc) from exc
        return self._base64_from_response(response)


def _provider_error(exc: Exception) -> ImageGenerationError:
    try:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            BadRequestError,
            InternalServerError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:  # pragma: no cover - OpenAI is a runtime dependency
        return ImageGenerationError("The image provider failed.")

    if isinstance(exc, APITimeoutError):
        return ImageGenerationError(
            "Image generation timed out. Please try again.",
            code="provider_timeout",
            retryable=True,
            status_code=504,
        )
    if isinstance(exc, APIConnectionError | InternalServerError):
        return ImageGenerationError(
            "The image provider is temporarily unavailable. Please try again.",
            code="provider_unavailable",
            retryable=True,
        )
    if isinstance(exc, RateLimitError):
        return ImageGenerationError(
            "Image generation is temporarily rate limited. Please try again later.",
            code="rate_limited",
            retryable=True,
            status_code=429,
        )
    if isinstance(exc, AuthenticationError | PermissionDeniedError):
        return ImageGenerationError(
            "Image generation is not configured for this project.",
            code="image_generation_not_configured",
            status_code=503,
        )
    if isinstance(exc, BadRequestError):
        error_code = getattr(exc, "code", None)
        if error_code == "moderation_blocked":
            return ImageGenerationError(
                "The image request was blocked by the provider's safety checks. Adjust the visual description and try again.",
                code="moderation_blocked",
                status_code=422,
            )
        return ImageGenerationError(
            "The image provider could not use this request. Adjust the visual description and try again.",
            code="invalid_image_request",
            status_code=422,
        )
    return ImageGenerationError("The image provider failed unexpectedly.")


class ImageGenerationService:
    def __init__(
        self,
        gateway: ImageGateway,
        *,
        model: str = "gpt-image-2.5-flare",
        quality: str = "medium",
        compression: int = 85,
        moderation: str = "auto",
    ) -> None:
        self.gateway = gateway
        self.model = model
        self.quality = quality
        self.compression = compression
        self.moderation = moderation

    def _request(self, prompt: str, size: str, safety_identifier: str) -> dict:
        request = {
            "model": self.model,
            "prompt": prompt,
            "size": size,
            "quality": self.quality,
            "output_format": "jpeg",
            "output_compression": self.compression,
            "moderation": self.moderation,
            "n": 1,
        }
        if safety_identifier:
            request["safety_identifier"] = safety_identifier
        return request

    def generate_persona(
        self,
        persona: Any,
        *,
        feedback: str = "",
        safety_identifier: str = "",
    ) -> dict[str, Any]:
        prompt = _persona_prompt(persona, feedback)
        encoded = self.gateway.generate(
            **self._request(prompt, PERSONA_SIZE, safety_identifier)
        )
        candidate = _normalized_data_url(encoded, expected_size=(1024, 1536))
        return {"candidate": candidate, "model": self.model, "warnings": []}

    def generate_adventure_poster(
        self,
        adventure: Any,
        personas: Sequence[Any],
        *,
        reference_images: Sequence[tuple[str, bytes]] = (),
        feedback: str = "",
        safety_identifier: str = "",
    ) -> dict[str, Any]:
        references = list(reference_images)
        warnings = []
        if len(references) < len(personas):
            warnings.append(
                "One or more personas have no accepted portrait; their descriptions were used instead."
            )
        if len(references) > MAX_POSTER_REFERENCES:
            warnings.append(
                "Only the first four persona portraits were used as visual references."
            )
        prompt = _poster_prompt(adventure, personas, feedback)
        request = self._request(prompt, POSTER_SIZE, safety_identifier)
        selected_references = [
            _named_image(name, content)
            for name, content in references[:MAX_POSTER_REFERENCES]
        ]
        if selected_references:
            encoded = self.gateway.edit(images=selected_references, **request)
        else:
            encoded = self.gateway.generate(**request)
        candidate = _normalized_data_url(encoded, expected_size=(1536, 1024))
        return {
            "candidate": candidate,
            "model": self.model,
            "warnings": warnings,
        }


def _value(source: Any, key: str) -> str:
    if isinstance(source, dict):
        value = source.get(key)
    else:
        value = getattr(source, key, None)
    return str(value or "").strip()


def _persona_prompt(persona: Any, feedback: str) -> str:
    name = f"{_value(persona, 'first_name')} {_value(persona, 'last_name')}".strip()
    prompt = f"""Create a realistic vertical conversational portrait for a language-learning adventure.

Character identity:
- Name: {name}
- Age: {_value(persona, 'age')}
- Gender: {_value(persona, 'gender')}
- Nationality and locale: {_value(persona, 'nationality')}; {_value(persona, 'target_locale')}
- Stable role: {_value(persona, 'role')}
- Character description: {_value(persona, 'description')}
- Canonical appearance and usual setting: {_value(persona, 'portrait_description')}

Composition requirements:
- Show one clearly visible character in their usual role-specific environment and natural working position.
- Frame the image from the learner's conversational viewpoint, as if the character is talking directly to the learner.
- Keep the face and the role-defining interaction area near the central safe region for responsive cropping.
- Include enough environment to make the character's role credible.
- Do not add prominent secondary characters, captions, logos, watermarks, or readable text.
- Photorealistic, natural light, welcoming but not posed like a studio headshot.
"""
    feedback = str(feedback or "").strip()
    if feedback:
        prompt += f"\nAdministrator refinement: {feedback[:1000]}"
    return prompt


def _poster_prompt(adventure: Any, personas: Sequence[Any], feedback: str) -> str:
    character_lines = []
    for persona in personas:
        name = f"{_value(persona, 'first_name')} {_value(persona, 'last_name')}".strip()
        character_lines.append(
            f"- {name}, {_value(persona, 'role')}: "
            f"{_value(persona, 'portrait_description') or _value(persona, 'description')}"
        )
    prompt = f"""Create a realistic landscape adventure poster for a language-learning story.

Adventure:
- Title: {_value(adventure, 'title')}
- Setting: {_value(adventure, 'setting')}
- Premise: {_value(adventure, 'description')}
- Story outline: {_value(adventure, 'story_outline') or _value(adventure, 'storyOutline')}
- Visual direction: {_value(adventure, 'poster_visual_direction')}

Canonical characters:
{chr(10).join(character_lines) or '- No principal character reference is available.'}

Composition requirements:
- Create one coherent cinematic travel-story image, not a collage.
- Preserve the recognizable appearance of supplied character references.
- Do not include captions, title lettering, logos, watermarks, or other readable text.
- Avoid depicting a later story outcome or spoiler.
"""
    feedback = str(feedback or "").strip()
    if feedback:
        prompt += f"\nAdministrator refinement: {feedback[:1000]}"
    return prompt


def _named_image(name: str, content: bytes) -> BytesIO:
    stream = BytesIO(content)
    stream.name = name
    return stream


def _normalized_data_url(encoded: str, *, expected_size: tuple[int, int]) -> str:
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (TypeError, ValueError) as exc:
        raise ImageGenerationError(
            "The image provider returned invalid image data.",
            code="invalid_image_output",
            retryable=True,
        ) from exc
    if not raw or len(raw) > MAX_OUTPUT_BYTES:
        raise ImageGenerationError(
            "The image provider returned an invalid image size.",
            code="invalid_image_output",
            retryable=True,
        )
    try:
        with Image.open(BytesIO(raw)) as opened:
            opened.verify()
        with Image.open(BytesIO(raw)) as opened:
            if opened.size != expected_size:
                raise ImageGenerationError(
                    "The image provider returned unexpected dimensions.",
                    code="invalid_image_output",
                    retryable=True,
                )
            image = ImageOps.exif_transpose(opened).convert("RGB")
            if image.size != expected_size:
                raise ImageGenerationError(
                    "The image provider returned unexpected dimensions.",
                    code="invalid_image_output",
                    retryable=True,
                )
            output = BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
    except ImageGenerationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ImageGenerationError(
            "The image provider returned invalid image data.",
            code="invalid_image_output",
            retryable=True,
        ) from exc
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode(
        "ascii"
    )
