"""Official Groq Python SDK wrapper with strict structured JSON output and retry handling."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable, Type, TypeVar

from groq import APIError, AuthenticationError, BadRequestError, Groq, RateLimitError
from pydantic import BaseModel, ValidationError

from app.config import get_groq_api_key, get_groq_model

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class GroqServiceError(Exception):
    """Base user-safe exception for Groq integration issues."""


class GroqConfigError(GroqServiceError):
    """Raised when GROQ_API_KEY is missing or empty."""


class GroqAuthError(GroqServiceError):
    """Raised when Groq rejects the configured API key."""


class GroqRateLimitError(GroqServiceError):
    """Raised when rate limits persist after retries."""


class GroqOutputError(GroqServiceError):
    """Raised when Groq returns invalid or unparseable structured JSON."""


def _sanitize_error_message(raw_message: str) -> str:
    """Ensure API keys or sensitive tokens never appear in error messages or logs."""
    api_key = get_groq_api_key()
    cleaned = raw_message or "Unexpected Groq API error."
    if api_key:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    return cleaned


def _inline_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve Pydantic $defs/$ref and enforce strict object properties for Groq constrained decoding."""
    working = json.loads(json.dumps(schema))
    defs = working.pop("$defs", {})

    def _resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref_name = node["$ref"].split("/")[-1]
                return _resolve(dict(defs[ref_name]))
            out = {k: _resolve(v) for k, v in node.items() if k != "default"}
            if out.get("type") == "object":
                out["additionalProperties"] = False
                if "properties" in out:
                    out["required"] = list(out["properties"].keys())
            return out
        if isinstance(node, list):
            return [_resolve(item) for item in node]
        return node

    return _resolve(working)


class GroqService:
    """Thin, testable service around the official Groq Python Client."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = 4,
    ) -> None:
        self._explicit_api_key = api_key
        self._explicit_model = model_name
        self._client_factory = client_factory
        self._sleep = sleep_fn
        self._max_retries = max_retries

    @property
    def model_name(self) -> str:
        return self._explicit_model or get_groq_model()

    def is_configured(self) -> bool:
        key = self._explicit_api_key if self._explicit_api_key is not None else get_groq_api_key()
        return bool(key and key.strip())

    def _get_client(self) -> Any:
        key = self._explicit_api_key if self._explicit_api_key is not None else get_groq_api_key()
        if not key or not key.strip():
            raise GroqConfigError(
                "GROQ_API_KEY is missing. Add GROQ_API_KEY=<your_key> to the .env file in the project root."
            )
        if self._client_factory is not None:
            return self._client_factory(key.strip())
        return Groq(api_key=key.strip())

    def verify_connection(self) -> dict[str, Any]:
        """Perform an actual lightweight API check to confirm key validity and model access."""
        client = self._get_client()
        model = self.model_name
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "Reply with the single word: OK"}],
                temperature=0.0,
                max_tokens=128,
            )
            text = (response.choices[0].message.content or "").strip() if response.choices else ""
            return {
                "connected": True,
                "model": model,
                "message": f"Connected to Groq ({model}).",
                "probe_reply": text[:30],
            }
        except Exception as exc:
            mapped = self._map_exception(exc)
            raise mapped from exc

    def generate_structured(
        self,
        *,
        system_instruction: str,
        prompt: str,
        response_schema: Type[T],
        temperature: float = 0.2,
    ) -> T:
        """Call Groq and validate output strictly against a Pydantic response_schema."""
        client = self._get_client()
        model = self.model_name
        strict_schema = _inline_strict_schema(response_schema.model_json_schema())
        schema_hint = (
            f"{system_instruction}\n\n"
            "You MUST respond ONLY with valid JSON matching this JSON schema:\n"
            f"{json.dumps(strict_schema)}"
        )

        last_error: Exception | None = None
        use_json_schema_mode = True

        for attempt in range(1, self._max_retries + 1):
            try:
                if use_json_schema_mode:
                    response_format: dict[str, Any] = {
                        "type": "json_schema",
                        "json_schema": {
                            "name": response_schema.__name__,
                            "strict": True,
                            "schema": strict_schema,
                        },
                    }
                    sys_content = system_instruction
                else:
                    response_format = {"type": "json_object"}
                    sys_content = schema_hint

                extra_kwargs: dict[str, Any] = {}
                if "gpt-oss" in model.lower():
                    extra_kwargs["reasoning_effort"] = "low"
                    extra_kwargs["max_completion_tokens"] = 4096

                completion = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": sys_content},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=temperature,
                    response_format=response_format,
                    **extra_kwargs,
                )

                raw_text = ""
                if getattr(completion, "choices", None):
                    raw_text = (completion.choices[0].message.content or "").strip()

                if not raw_text:
                    raise GroqOutputError("Groq returned an empty response.")

                if raw_text.startswith("```"):
                    lines = raw_text.splitlines()
                    if len(lines) >= 3:
                        raw_text = "\n".join(lines[1:-1]).strip()

                data = json.loads(raw_text)
                return response_schema.model_validate(data)

            except BadRequestError as exc:
                msg = _sanitize_error_message(str(exc)).lower()
                if use_json_schema_mode and (
                    "json_schema" in msg or "response_format" in msg or "strict" in msg
                ):
                    use_json_schema_mode = False
                    continue
                if "json_validate_failed" in msg or "failed to generate json" in msg:
                    last_error = GroqOutputError(
                        f"Groq JSON validation failed on attempt {attempt}: {_sanitize_error_message(str(exc))}"
                    )
                    if attempt < self._max_retries:
                        self._sleep(min(2.0 ** (attempt - 1), 6.0))
                        continue
                    raise last_error from exc
                mapped = self._map_exception(exc)
                raise mapped from exc

            except (json.JSONDecodeError, ValidationError, GroqOutputError) as exc:
                last_error = GroqOutputError(
                    f"Structured output validation failed on attempt {attempt}: {_sanitize_error_message(str(exc))}"
                )
                logger.warning("Groq output validation error (attempt %d/%d)", attempt, self._max_retries)
                if attempt < self._max_retries:
                    self._sleep(min(2.0 ** (attempt - 1), 6.0))
                continue

            except Exception as exc:
                mapped = self._map_exception(exc)
                last_error = mapped
                if isinstance(mapped, GroqAuthError):
                    raise mapped from exc
                if attempt < self._max_retries:
                    delay = min(4.0 * attempt, 20.0) if isinstance(mapped, GroqRateLimitError) else min(2.0 ** attempt, 12.0)
                    logger.warning(
                        "Transient Groq error on attempt %d/%d; retrying in %.1fs",
                        attempt,
                        self._max_retries,
                        delay,
                    )
                    self._sleep(delay)
                    continue
                raise mapped from exc

        assert last_error is not None
        raise last_error

    def _map_exception(self, exc: Exception) -> GroqServiceError:
        """Convert Groq SDK or network exceptions into user-friendly, secret-free errors."""
        if isinstance(exc, GroqServiceError):
            return exc

        status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        msg = _sanitize_error_message(str(exc))
        lower_msg = msg.lower()

        if (
            isinstance(exc, AuthenticationError)
            or status_code in (401, 403)
            or "invalid api key" in lower_msg
            or "authentication" in lower_msg
        ):
            return GroqAuthError(
                "Groq API key was rejected. Please check GROQ_API_KEY in your .env file."
            )
        if (
            isinstance(exc, RateLimitError)
            or status_code == 429
            or "rate limit" in lower_msg
            or "quota" in lower_msg
            or "too many requests" in lower_msg
        ):
            hint = ""
            if "try again in" in lower_msg:
                idx = lower_msg.find("try again in")
                snippet = msg[idx : idx + 36].split(".")[0]
                hint = f" ({snippet})."
            return GroqRateLimitError(
                f"Groq API rate limit reached{hint} Completed batches are saved; please retry shortly or switch GROQ_MODEL in .env."
            )
        if status_code == 404 or "model_not_found" in lower_msg or "does not exist" in lower_msg:
            return GroqServiceError(
                f"Configured Groq model '{self.model_name}' was not found or is unavailable. Update GROQ_MODEL in .env (e.g., openai/gpt-oss-20b)."
            )
        if isinstance(exc, APIError):
            return GroqServiceError(f"Groq API request failed (status {status_code or 'unknown'}).")
        return GroqServiceError(f"Unable to reach Groq API: {msg}")
