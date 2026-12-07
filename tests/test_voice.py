"""
MediMind 5.0 tests - multilingual NLP + voice API.

Covers:
  * Multilingual symptom canonicalization (English/Hindi/Kannada -> the
    SAME canonical symptoms through the EXISTING extractor)
  * Negation / duration / severity preservation across languages
  * Language auto-detection
  * /voice endpoints: languages, capabilities, normalize, search
  * Voice settings endpoint + validation
  * Voice-message privacy: owner-scoped access, opt-in audio storage
  * Regression: English passthrough is unchanged (no behaviour drift)
"""

from __future__ import annotations

import uuid

import pytest

from nlp.language_service import SUPPORTED_LANGUAGES, canonicalize, detect_language
from nlp.symptom_extractor import extract_symptom_details


# ==================================================================
# Multilingual NLP core
# ==================================================================


class TestMultilingualCanonicalization:
    def test_english_passthrough_unchanged(self):
        result = canonicalize("I have severe headache and fever", "en")
        assert result.translated_text == "I have severe headache and fever"
        assert result.was_translated is False

    def test_english_extraction_unchanged(self):
        details = extract_symptom_details("I have stomach pain")
        assert details["symptoms"] == ["stomach pain"]

    def test_hindi_stomach_pain_same_as_english(self):
        # Spec example: "मुझे पेट में दर्द है" must reach stomach pain
        result = canonicalize("मुझे पेट में दर्द है", "hi")
        details = extract_symptom_details(result.translated_text)
        assert details["symptoms"] == ["stomach pain"]

    def test_kannada_stomach_pain_same_as_english(self):
        # Spec example: "ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ"
        result = canonicalize("ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ", "kn")
        details = extract_symptom_details(result.translated_text)
        assert details["symptoms"] == ["stomach pain"]

    def test_three_languages_same_canonical_symptom(self):
        english = extract_symptom_details(canonicalize("I have fever and headache", "en").translated_text)
        hindi = extract_symptom_details(canonicalize("मुझे बुखार और सिरदर्द है", "hi").translated_text)
        kannada = extract_symptom_details(canonicalize("ನನಗೆ ಜ್ವರ ಮತ್ತು ತಲೆನೋವು ಇದೆ", "kn").translated_text)
        for result in (hindi, kannada):
            assert set(result["symptoms"]) == set(english["symptoms"])

    def test_hindi_negation_preserved(self):
        # Spec: "मुझे खांसी नहीं है" -> cough NEGATED, never present
        result = canonicalize("मुझे खांसी नहीं है", "hi")
        details = extract_symptom_details(result.translated_text)
        assert details["symptoms"] == []
        assert "cough" in details["negated_symptoms"]

    def test_kannada_negation_preserved(self):
        result = canonicalize("ನನಗೆ ಕೆಮ್ಮು ಇಲ್ಲ", "kn")
        details = extract_symptom_details(result.translated_text)
        assert "cough" in details["negated_symptoms"]

    def test_kannada_duration_preserved(self):
        # Spec: "ನನಗೆ ಎರಡು ದಿನಗಳಿಂದ ಜ್ವರ ಇದೆ" -> fever + two days
        result = canonicalize("ನನಗೆ ಎರಡು ದಿನಗಳಿಂದ ಜ್ವರ ಇದೆ", "kn")
        details = extract_symptom_details(result.translated_text)
        assert details["symptoms"] == ["fever"]
        assert details["duration"] is not None
        assert "2" in details["duration"] or "two" in details["duration"]

    def test_hindi_duration_preserved(self):
        result = canonicalize("मुझे दो दिनों से बुखार है", "hi")
        details = extract_symptom_details(result.translated_text)
        assert details["symptoms"] == ["fever"]
        assert details["duration"] is not None

    def test_hindi_severity_preserved(self):
        result = canonicalize("मुझे तेज बुखार है", "hi")
        details = extract_symptom_details(result.translated_text)
        assert "high fever" in details["symptoms"]

    def test_language_auto_detection(self):
        assert detect_language("ನನಗೆ ಜ್ವರ ಇದೆ") == "kn"
        assert detect_language("मुझे बुखार है") == "hi"
        assert detect_language("I have fever") == "en"

    def test_auto_language_canonicalizes(self):
        result = canonicalize("ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ", "auto")
        assert extract_symptom_details(result.translated_text)["symptoms"] == ["stomach pain"]

    def test_unknown_language_never_crashes(self):
        result = canonicalize("Bonjour le monde", "xx")
        assert result.translated_text == "Bonjour le monde"

    def test_empty_input(self):
        result = canonicalize("", "en")
        assert result.translated_text == ""

    def test_all_ten_language_dictionaries_exist(self):
        expected = {"hi", "kn", "te", "ta", "ml", "mr", "bn", "gu", "pa", "ur"}
        assert expected <= set(SUPPORTED_LANGUAGES.keys())


# ==================================================================
# /voice API endpoints
# ==================================================================


def _unique_email(prefix="voice") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


@pytest.fixture(scope="module")
def patient_token(client):
    email = _unique_email()
    resp = client.post(
        "/auth/register",
        json={"name": "Voice Patient", "email": email, "password": "StrongPass123"},
    )
    assert resp.status_code == 201
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def patient_headers(patient_token):
    return {"Authorization": f"Bearer {patient_token}"}


class TestVoiceEndpoints:
    def test_languages_public(self, client):
        resp = client.get("/voice/languages")
        assert resp.status_code == 200
        codes = {lang["code"] for lang in resp.json()["languages"]}
        assert {"en", "hi", "kn", "te", "ta", "ml", "mr", "bn", "gu", "pa", "ur"} <= codes
        for lang in resp.json()["languages"]:
            assert lang["locale"] and lang["native"]

    def test_capabilities_public(self, client):
        resp = client.get("/voice/capabilities")
        assert resp.status_code == 200
        body = resp.json()
        assert "hi" in body["server_processing_languages"]
        assert body["audio_storage"] == "opt-in per user (save_voice_messages)"

    def test_normalize_kannada(self, client):
        resp = client.post(
            "/voice/normalize",
            json={"text": "ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ", "language": "kn"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["was_translated"] is True
        assert body["extracted_symptoms"] == ["stomach pain"]
        assert body["original_text"] == "ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ"

    def test_normalize_english_passthrough(self, client):
        resp = client.post(
            "/voice/normalize",
            json={"text": "I have fever", "language": "en"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["was_translated"] is False
        assert body["extracted_symptoms"] == ["fever"]

    def test_search_kannada_maps_to_dataset_symptom(self, client):
        resp = client.post(
            "/voice/search",
            json={"query": "ತಲೆನೋವು", "language": "kn"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["matches"][0] == "headache"
        assert body["was_translated"] is True

    def test_search_english(self, client):
        resp = client.post("/voice/search", json={"query": "heada", "language": "en"})
        assert resp.status_code == 200
        assert "headache" in resp.json()["matches"]

    def test_search_never_invents_symptoms(self, client):
        resp = client.post("/voice/search", json={"query": "zzzqqq", "language": "en"})
        assert resp.status_code == 200
        assert resp.json()["matches"] == []

    def test_voice_settings_requires_auth(self, client):
        assert client.get("/voice/settings").status_code == 401

    def test_voice_settings_roundtrip(self, client, patient_headers):
        resp = client.put(
            "/voice/settings",
            json={"voice_enabled": True, "auto_speak": True, "speech_rate": 1.25,
                  "preferred_language": "kn"},
            headers=patient_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["voice_enabled"] is True
        assert body["auto_speak"] is True
        assert body["speech_rate"] == 1.25
        assert body["preferred_language"] == "kn"

    def test_voice_settings_rejects_bad_language(self, client, patient_headers):
        resp = client.put("/voice/settings", json={"preferred_language": "kl"},
                          headers=patient_headers)
        assert resp.status_code == 422

    def test_voice_settings_rejects_bad_rate(self, client, patient_headers):
        resp = client.put("/voice/settings", json={"speech_rate": 5.0},
                          headers=patient_headers)
        assert resp.status_code == 422


# ==================================================================
# Multilingual input through the EXISTING pipeline endpoints
# ==================================================================


class TestExistingPipelineWithLanguage:
    def test_symptom_analyze_accepts_kannada(self, client):
        resp = client.post(
            "/symptoms/analyze",
            json={"text": "ನನಗೆ ಜ್ವರ ಮತ್ತು ತಲೆನೋವು ಇದೆ", "language": "kn"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["extracted_symptoms"]) == {"fever", "headache"}

    def test_prediction_accepts_hindi(self, client, patient_headers):
        resp = client.post(
            "/prediction/predict",
            json={"text": "मुझे बुखार और सिरदर्द है", "language": "hi",
                  "save_history": False},
            headers=patient_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["extracted_symptoms"]) == {"fever", "headache"}
        assert body["predicted_condition"]
        assert body["executed_agents"]  # same agent pipeline as English

    def test_chat_accepts_kannada(self, client, patient_headers):
        resp = client.post(
            "/chat/message",
            json={"message": "ನನಗೆ ಹೊಟ್ಟೆ ನೋವು ಇದೆ", "language": "kn"},
            headers=patient_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["extracted_symptoms"] == ["stomach pain"]


# ==================================================================
# Voice messages: privacy + ownership
# ==================================================================


@pytest.fixture(scope="module")
def patient_b_token(client):
    email = _unique_email("voice-b")
    resp = client.post(
        "/auth/register",
        json={"name": "Voice Patient B", "email": email, "password": "StrongPass123"},
    )
    assert resp.status_code == 201
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def patient_b_headers(patient_b_token):
    return {"Authorization": f"Bearer {patient_b_token}"}


class TestVoiceMessages:
    def _enable_storage(self, client, headers):
        resp = client.put("/voice/settings", json={"save_voice_messages": True}, headers=headers)
        assert resp.status_code == 200

    def test_storage_requires_opt_in(self, client, patient_headers):
        # Ensure the pref is OFF for a fresh state
        client.put("/voice/settings", json={"save_voice_messages": False}, headers=patient_headers)
        resp = client.post(
            "/voice/messages",
            json={"transcript": "I have fever", "language": "en"},
            headers=patient_headers,
        )
        assert resp.status_code == 403

    def test_store_and_retrieve_own_message(self, client, patient_headers):
        self._enable_storage(client, patient_headers)
        resp = client.post(
            "/voice/messages",
            json={"transcript": "ನನಗೆ ಜ್ವರ ಇದೆ", "language": "kn", "duration_seconds": 4.2},
            headers=patient_headers,
        )
        assert resp.status_code == 201
        message_id = resp.json()["id"]

        listing = client.get("/voice/messages", headers=patient_headers).json()
        assert any(m["id"] == message_id for m in listing["messages"])

    def test_audio_storage_opt_in(self, client, patient_headers):
        self._enable_storage(client, patient_headers)
        import base64

        blob = base64.b64encode(b"RIFF fake audio bytes").decode()
        resp = client.post(
            "/voice/messages",
            json={"transcript": "hello", "language": "en",
                  "audio_base64": blob, "audio_format": "audio/wav"},
            headers=patient_headers,
        )
        assert resp.status_code == 201
        assert resp.json()["has_audio"] is True

        detail = client.get(f"/voice/messages/{resp.json()['id']}/audio", headers=patient_headers)
        assert detail.status_code == 200
        assert detail.json()["audio_format"] == "audio/wav"

    def test_audio_rejected_for_other_user(self, client, patient_b_headers, patient_headers):
        # Patient A stores a message; Patient B must NOT read its audio
        self._enable_storage(client, patient_headers)
        created = client.post(
            "/voice/messages",
            json={"transcript": "private audio", "language": "en"},
            headers=patient_headers,
        ).json()

        resp = client.get(f"/voice/messages/{created['id']}/audio", headers=patient_b_headers)
        assert resp.status_code == 404  # no existence leak

    def test_delete_other_users_message_forbidden(self, client, patient_b_headers, patient_headers):
        self._enable_storage(client, patient_headers)
        created = client.post(
            "/voice/messages",
            json={"transcript": "delete guard", "language": "en"},
            headers=patient_headers,
        ).json()

        resp = client.delete(f"/voice/messages/{created['id']}", headers=patient_b_headers)
        assert resp.status_code == 404

    def test_audio_size_limit(self, client, patient_headers):
        self._enable_storage(client, patient_headers)
        import base64

        # 5.4 MB raw (~7.2 MB base64) passes the field limit but trips the
        # server-side 5 MB byte cap -> 413.
        blob = base64.b64encode(b"x" * 5_400_000).decode()
        resp = client.post(
            "/voice/messages",
            json={"transcript": "too big", "language": "en", "audio_base64": blob},
            headers=patient_headers,
        )
        assert resp.status_code == 413

    def test_invalid_base64_rejected(self, client, patient_headers):
        self._enable_storage(client, patient_headers)
        resp = client.post(
            "/voice/messages",
            json={"transcript": "bad blob", "language": "en",
                  "audio_base64": "!!!not-base64!!!", "audio_format": "audio/wav"},
            headers=patient_headers,
        )
        assert resp.status_code == 422

    def test_voice_analytics_admin_only(self, client, patient_headers):
        resp = client.get("/voice/admin/voice-analytics", headers=patient_headers)
        assert resp.status_code == 403
