"""
MediMind Agents - Interaction Agent.

Responsible for the user-facing layer of the assessment:
  * classifying the intent of the user's message
  * acknowledging what the system understood (never a diagnosis)
  * asking for missing information (symptoms, duration, severity)
  * surfacing emergency guidance when the Recommendation Agent flags one

It does NOT interpret symptoms itself; it only orchestrates conversation
quality around the workflow state.
"""

from __future__ import annotations

import re

GREETING_PATTERN = re.compile(
    r"^(hi|hii+|hey|hello|good (morning|afternoon|evening)|namaste|thanks|thank you|ok|okay)[\s!.]*$",
    re.IGNORECASE,
)

HELP_PATTERN = re.compile(
    r"\b(help|what can you do|how (do|does) (this|it) work|instructions)\b",
    re.IGNORECASE,
)


def classify_intent(message: str) -> str:
    """Very lightweight intent classifier (keyword + pattern based).

    Intent is used purely to shape the interaction; clinical processing
    only happens for the 'assess' and 'chat' intents.
    """
    text = (message or "").strip()
    if not text:
        return "empty"
    if GREETING_PATTERN.match(text):
        return "greet"
    if HELP_PATTERN.search(text):
        return "help"
    if len(text.split()) <= 2 and "?" in text:
        return "help"
    return "chat" if "?" in text else "assess"


class InteractionAgent:
    """Conversational front-end of the assessment workflow."""

    name = "InteractionAgent"

    def run(self, state) -> object:
        """Prepare conversational context; called first in the graph."""
        message = (state.user_message or "").strip()

        if state.intent == "auto":
            state.intent = classify_intent(message)

        if not message and not state.extracted_symptoms:
            state.add_error("No input provided. Please describe how you are feeling.")

        # If the user has not mentioned a duration, politely ask for it.
        # This is conversation guidance, never a medical instruction.
        if state.has_symptoms and not state.duration:
            state.clarifications.append(
                "How long have you been experiencing these symptoms?"
            )
        return state
