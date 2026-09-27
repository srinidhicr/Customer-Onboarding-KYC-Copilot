"""Context Compressor: Summarizes older conversational turns to bound prompt size.

Avoids unbounded context growth across long multi-turn interactions.
"""

from typing import Any, Dict, List, Tuple


def compress_conversation_history(
    history: List[Dict[str, Any]],
    max_recent_turns: int = 4,
) -> Tuple[str, List[Dict[str, Any]]]:
    """Compress conversation history if it exceeds max_recent_turns.

    Args:
        history: List of interaction turns (e.g. [{"role": "user", "content": "..."}, ...]).
        max_recent_turns: Number of recent turns to preserve in full.

    Returns:
        Tuple of (summary_of_older_turns, recent_turns).
    """
    if not history or len(history) <= max_recent_turns:
        return ("", history)

    older_turns = history[:-max_recent_turns]
    recent_turns = history[-max_recent_turns:]

    # Build concise summary of older turns
    summary_parts = []
    for turn in older_turns:
        role = turn.get("role", "unknown").capitalize()
        content = turn.get("content", "")
        # Truncate content to 100 chars for summary
        snippet = content[:100] + ("..." if len(content) > 100 else "")
        summary_parts.append(f"{role}: {snippet}")

    summary = "Prior conversation summary:\n" + "\n".join(summary_parts)
    return (summary, recent_turns)
