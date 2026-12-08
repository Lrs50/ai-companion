import httpx

from ai_companion.domain.agent import WebSearchResult

_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _extract_answer_and_sources(payload: object) -> tuple[str, list[str]]:
    if not isinstance(payload, dict):
        return "", []

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return "", []

    first_candidate = candidates[0]
    if not isinstance(first_candidate, dict):
        return "", []

    text_chunks: list[str] = []
    content = first_candidate.get("content")
    if isinstance(content, dict):
        parts = content.get("parts")
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, dict):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        text_chunks.append(text.strip())

    sources: list[str] = []
    seen_sources: set[str] = set()
    grounding_metadata = first_candidate.get("groundingMetadata")
    if isinstance(grounding_metadata, dict):
        grounding_chunks = grounding_metadata.get("groundingChunks")
        if isinstance(grounding_chunks, list):
            for chunk in grounding_chunks:
                if not isinstance(chunk, dict):
                    continue
                web_info = chunk.get("web")
                if not isinstance(web_info, dict):
                    continue
                uri = web_info.get("uri")
                if isinstance(uri, str) and uri.strip() and uri not in seen_sources:
                    seen_sources.add(uri)
                    sources.append(uri)

    return "\n\n".join(text_chunks).strip(), sources


class GeminiWebSearcher:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-flash-latest",
        timeout_seconds: float = 20.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def search(self, *, query: str) -> WebSearchResult:
        if not self._api_key:
            return WebSearchResult(
                answer="Web search is unavailable right now because no API key is configured.",
                sources=[],
            )

        cleaned_query = query.strip()
        if not cleaned_query:
            return WebSearchResult(
                answer="No search query was provided.",
                sources=[],
            )

        url = f"{_GEMINI_API_BASE}/{self._model}:generateContent"
        request_body: dict[str, object] = {
            "contents": [{"parts": [{"text": cleaned_query}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}},
        }
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(url, headers=headers, json=request_body)
                response.raise_for_status()
                payload: object = response.json()
        except httpx.TimeoutException:
            return WebSearchResult(
                answer="Web search timed out before a result came back.",
                sources=[],
            )
        except httpx.HTTPStatusError as exc:
            return WebSearchResult(
                answer=f"Web search failed with status {exc.response.status_code}.",
                sources=[],
            )
        except (httpx.HTTPError, ValueError):
            return WebSearchResult(
                answer="Web search could not be completed right now.",
                sources=[],
            )

        answer, sources = _extract_answer_and_sources(payload)
        if not answer:
            return WebSearchResult(
                answer="Web search returned no summary for that query.",
                sources=sources,
            )

        return WebSearchResult(answer=answer, sources=sources)
