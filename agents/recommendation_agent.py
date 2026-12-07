"""
MediMind Agents - Recommendation Agent.

Converts the ML prediction and user context into clear, safe, general
health guidance. Rules of conduct:

  * only GENERAL well-being guidance and dataset-derived condition context
  * never prescribes medication or doses
  * never claims certainty; always points to a healthcare professional
  * escalates to emergency guidance when red-flag symptoms appear

Recommendations are clearly separated from the ML prediction in every
API response and in the UI.
"""

from __future__ import annotations

# ------------------------------------------------------------------
# Red-flag symptoms that always trigger urgent-care guidance.
# This is a safety net independent of the ML prediction.
# ------------------------------------------------------------------

EMERGENCY_SYMPTOMS = {
    "chest pain": "Chest pain can indicate a serious heart or lung problem.",
    "difficulty breathing": "Breathing difficulty can deteriorate quickly and needs urgent evaluation.",
    "shortness of breath": "Breathing difficulty can deteriorate quickly and needs urgent evaluation.",
    "loss of consciousness": "Fainting or unconsciousness requires immediate emergency care.",
    "seizures": "Active or repeated seizures require urgent medical attention.",
    "facial drooping": "Sudden facial drooping may be a sign of a stroke - seek emergency care now.",
    "speech difficulty": "Sudden speech difficulty may be a sign of a stroke - seek emergency care now.",
    "sudden weakness": "Sudden one-sided weakness may be a sign of a stroke - seek emergency care now.",
    "severe abdominal pain": "Severe abdominal pain can indicate an acute condition needing urgent review.",
    "fear of water": "Fear of water with other symptoms can indicate a critical infection - seek emergency care.",
    "confusion": "New confusion can indicate a serious underlying problem - seek urgent medical care.",
}

# Condition-specific general precautions (self-care guidance, not treatment)
CONDITION_PRECAUTIONS: dict[str, list[str]] = {
    "Common Cold": [
        "Rest and drink plenty of fluids.",
        "Use warm saline gargles for throat discomfort.",
        "Monitor symptoms; most colds improve within a week.",
    ],
    "Influenza": [
        "Rest, hydrate, and monitor your temperature.",
        "Stay home to avoid spreading infection to others.",
        "Seek care if fever persists beyond 3 days or breathing becomes difficult.",
    ],
    "COVID-19": [
        "Follow current public-health guidance on isolation and testing.",
        "Rest, hydrate, and monitor oxygen level and temperature if possible.",
        "Seek care urgently if breathing becomes difficult.",
    ],
    "Migraine": [
        "Rest in a quiet, dark room during episodes.",
        "Identify and avoid personal triggers (skipped meals, poor sleep, stress).",
        "Discuss recurring headaches with a doctor for a management plan.",
    ],
    "Diabetes": [
        "Follow any dietary plan already given by your doctor.",
        "Do not stop or change any prescribed medication on your own.",
        "Schedule a consultation to review blood-sugar control.",
    ],
    "Hypertension": [
        "Reduce salt intake and avoid smoking.",
        "Have your blood pressure checked regularly.",
        "Consult a doctor before making any medication changes.",
    ],
    "Asthma": [
        "Avoid known triggers (dust, smoke, strong odours).",
        "Keep your prescribed inhaler accessible if one has been prescribed.",
        "Seek urgent care if breathing difficulty worsens.",
    ],
    "Food Poisoning": [
        "Sip oral rehydration fluids frequently to prevent dehydration.",
        "Eat light, easily digestible food until symptoms settle.",
        "Seek care if you cannot keep fluids down or see blood in stool.",
    ],
    "Anemia": [
        "Include iron-rich foods in your diet as advised by a professional.",
        "Ask a doctor to confirm the cause with a blood test.",
    ],
    "Gastritis": [
        "Avoid spicy, acidic, and heavily fried foods for now.",
        "Eat smaller, more frequent meals.",
        "Consult a doctor if pain persists or worsens.",
    ],
    "Typhoid": [
        "Maintain hydration with safe, clean fluids.",
        "Follow your doctor's advice on testing and treatment promptly.",
    ],
    "Dengue": [
        "Watch for warning signs: severe abdominal pain, persistent vomiting, bleeding gums.",
        "Use mosquito protection at home to prevent spread.",
        "Seek urgent care immediately if warning signs appear.",
    ],
    "Anxiety Disorder": [
        "Try slow breathing exercises when symptoms spike.",
        "Limit caffeine and prioritize regular sleep.",
        "Consider speaking with a mental-health professional.",
    ],
    "Depression": [
        "Stay connected with people you trust; isolation usually worsens mood.",
        "Maintain a simple daily routine of sleep, meals, and light activity.",
        "Reach out to a mental-health professional - support is effective.",
    ],
}

# Sensible generic plan when a condition has no specific entry
GENERIC_PRECAUTIONS = [
    "Rest adequately and stay hydrated.",
    "Monitor your symptoms and note any changes.",
    "Consult a qualified healthcare professional for an accurate diagnosis.",
]

ALWAYS_INCLUDE = [
    "This is an AI-generated preliminary assessment, not a medical diagnosis.",
    "Please consult a qualified doctor before making any health decision.",
]


class RecommendationAgent:
    """Turns predictions into general guidance and safety messaging."""

    name = "RecommendationAgent"

    def run(self, state) -> object:
        symptoms = set(state.extracted_symptoms or [])

        # 1. Red-flag check (independent of what the model predicted)
        for symptom in symptoms:
            if symptom in EMERGENCY_SYMPTOMS:
                state.emergency_warning = (
                    f"Warning: {EMERGENCY_SYMPTOMS[symptom]} Please seek "
                    "emergency medical assistance immediately."
                )
                break

        # 2. Condition-specific precautions (from the prediction)
        if state.predicted_condition:
            state.precautions = list(
                CONDITION_PRECAUTIONS.get(state.predicted_condition, GENERIC_PRECAUTIONS)
            )

        # 3. General next steps
        state.recommendations = list(ALWAYS_INCLUDE)
        if state.predicted_condition:
            state.recommendations.insert(
                0,
                f"Consider consulting a doctor to confirm or rule out "
                f"{state.predicted_condition}.",
            )
        if state.is_emergency:
            state.recommendations.insert(0, "Seek emergency care immediately.")

        return state
