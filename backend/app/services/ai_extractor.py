import json
import logging
import re
from datetime import date, timedelta

import httpx

from app.config import Settings
from app.models.task import TaskPriority

logger = logging.getLogger("teamboard.ai")


def _detect_priority(text: str) -> TaskPriority:
    lower = text.lower()
    if any(w in lower for w in ("urgent", "asap", "blocker", "critical", "p0")):
        return TaskPriority.URGENT
    if any(w in lower for w in ("high", "important", "p1", "priority")):
        return TaskPriority.HIGH
    if any(w in lower for w in ("low", "minor", "nice to have", "later")):
        return TaskPriority.LOW
    return TaskPriority.MEDIUM


def _detect_due_date(text: str) -> str | None:
    iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if iso_match:
        return iso_match.group(1)
    lower = text.lower()
    today = date.today()
    if "today" in lower:
        return today.isoformat()
    if "tomorrow" in lower:
        return (today + timedelta(days=1)).isoformat()
    if "next week" in lower:
        return (today + timedelta(days=7)).isoformat()
    return None


def _local_fallback_extract(notes: str) -> list[dict]:
    """Deterministic fallback parser when no external LLM API key is configured."""
    suggestions: list[dict] = []
    seen_titles: set[str] = set()

    for raw_line in notes.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Skip section header lines like "Weekly Sync:" or "Action Items:"
        if line.endswith(":") and not re.match(r"^(todo|action|task|follow[- ]?up|ai)\s*:", line, re.IGNORECASE):
            continue

        # Strip common bullet/checkbox/action prefixes
        cleaned = re.sub(r"^([-*•]|\d+[.)]|\[[ xX]?\])\s*", "", line).strip()
        is_explicit_action = bool(
            re.match(r"^(todo|action|task|follow[- ]?up|ai)\s*:\s*", cleaned, re.IGNORECASE)
            or re.match(r"^([-*•]|\d+[.)]|\[ \])\s+", line)
        )
        cleaned = re.sub(
            r"^(todo|action|task|follow[- ]?up|ai)\s*:\s*", "", cleaned, flags=re.IGNORECASE
        ).strip()

        if len(cleaned) < 4:
            continue
        if not is_explicit_action and len(suggestions) >= 1 and ":" not in line:
            # Skip plain narrative lines once we already have structured action items
            continue

        title = cleaned[:120]
        if title.lower() in seen_titles:
            continue
        seen_titles.add(title.lower())

        suggestions.append(
            {
                "title": title,
                "description": cleaned if len(cleaned) > 120 else f"From meeting notes: {cleaned}",
                "priority": _detect_priority(cleaned).value,
                "due_date": _detect_due_date(cleaned),
            }
        )
        if len(suggestions) >= 15:
            break

    if not suggestions and notes.strip():
        snippet = notes.strip().splitlines()[0][:120]
        suggestions.append(
            {
                "title": snippet,
                "description": notes.strip()[:1000],
                "priority": _detect_priority(notes).value,
                "due_date": _detect_due_date(notes),
            }
        )
    return suggestions


def _normalize_suggestions(raw_items: list[dict]) -> list[dict]:
    normalized = []
    valid_priorities = {p.value for p in TaskPriority}
    for item in raw_items[:15]:
        title = str(item.get("title") or "").strip()[:240]
        if not title:
            continue
        desc = str(item.get("description") or "").strip()[:4000]
        prio = str(item.get("priority") or "medium").lower()
        if prio not in valid_priorities:
            prio = "medium"
        due = item.get("due_date")
        if due is not None and not re.match(r"^20\d{2}-\d{2}-\d{2}$", str(due)):
            due = None
        normalized.append(
            {"title": title, "description": desc, "priority": prio, "due_date": due}
        )
    return normalized


async def extract_tasks_from_notes(notes: str, settings: Settings) -> tuple[str, list[dict]]:
    """Extract suggested tasks without persisting them so the user can review first."""
    prompt = (
        "Extract actionable tasks from the following meeting notes. "
        "Return a JSON array of objects with keys: "
        '"title" (string), "description" (string), '
        '"priority" (one of low, medium, high, urgent), '
        '"due_date" (YYYY-MM-DD or null).\n\nMeeting notes:\n' + notes
    )

    if settings.gemini_api_key:
        try:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={settings.gemini_api_key}"
            )
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseMimeType": "application/json"},
                    },
                )
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    items = _normalize_suggestions(parsed)
                    if items:
                        return "gemini", items
        except Exception as exc:
            logger.warning("Gemini extraction failed, falling back to local parser: %s", exc)

    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [
                            {"role": "system", "content": "Return only valid JSON: {\"tasks\": [...]}"},
                            {"role": "user", "content": prompt},
                        ],
                        "response_format": {"type": "json_object"},
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                raw_list = parsed if isinstance(parsed, list) else parsed.get("tasks", [])
                items = _normalize_suggestions(raw_list)
                if items:
                    return "openai", items
        except Exception as exc:
            logger.warning("OpenAI extraction failed, falling back to local parser: %s", exc)

    return "local-fallback", _local_fallback_extract(notes)
