"""Claude (Anthropic) backend for ScreenSense's optional AI analysis.

Called only from ai_request.analyze_approved_evidence(), after the GUI has obtained consent and the
evidence has been validated. It sends exactly what the OpenAI backend sends: the same instructions,
the approved screenshot (PNG), the approved OCR text, the user's question and bounded chat history.

Credentials are resolved by the SDK: ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or an `ant auth login`
profile. No key is stored or logged here.
"""

import base64

MODEL = "claude-opus-5-5"


def analyze(validated, instructions, question, history, error_cls, client=None):
    """Return the answer text, or raise error_cls with a user-facing message."""
    import anthropic

    content = []
    if validated["mode"] == "screenshot_and_ocr":
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": "image/png",
            "data": base64.standard_b64encode(validated["screenshot_bytes"]).decode("ascii")}})
    content.append({"type": "text", "text": (
        "User question:\n" + question.strip() +
        "\n\nNewly approved OCR evidence:\n" + (validated["ocr_text"] or "(No OCR text provided)"))})
    messages = [{"role": t["role"], "content": t["content"]} for t in history]
    messages.append({"role": "user", "content": content})

    if client is None:
        client = anthropic.Anthropic(timeout=120.0, max_retries=1)
    try:
        # Server-side fallback: if a safety classifier declines, the API retries on a fallback model.
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=instructions,
            messages=messages,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise error_cls("Claude API authentication failed (HTTP 401). Check ANTHROPIC_API_KEY.") from exc
    except anthropic.PermissionDeniedError as exc:
        raise error_cls("Claude API permission denied (HTTP 403).") from exc
    except anthropic.RateLimitError as exc:
        raise error_cls("Claude API rate limit or quota exceeded (HTTP 429). Check your API usage limits.") from exc
    except anthropic.BadRequestError as exc:
        raise error_cls("Claude API rejected the request (HTTP 400).") from exc
    except anthropic.NotFoundError as exc:
        raise error_cls("Claude API model or endpoint not found (HTTP 404).") from exc
    except anthropic.APIStatusError as exc:
        raise error_cls(f"Claude API error (HTTP {exc.status_code}). Please retry later.") from exc
    except anthropic.APITimeoutError as exc:
        raise error_cls("Claude API request timed out.") from exc
    except anthropic.APIConnectionError as exc:
        raise error_cls("Could not connect to the Claude API.") from exc

    if response.stop_reason == "refusal":
        raise error_cls("The AI declined to analyze this evidence. No answer was accepted.")
    if response.stop_reason == "max_tokens":
        raise error_cls("AI response incomplete. Please retry; no partial answer was accepted.")
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise error_cls("The AI service returned no readable explanation.")
    return text
