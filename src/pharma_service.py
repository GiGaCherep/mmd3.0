import os
import logging
import requests

logger = logging.getLogger(__name__)

OPENFDA_URL = os.getenv("OPENFDA_URL", "https://api.fda.gov/drug/label.json")
OPENFDA_TIMEOUT = float(os.getenv("PHARMA_TIMEOUT", "10"))
PHARMA_EXTERNAL_API_ENABLED = os.getenv("PHARMA_EXTERNAL_API_ENABLED", "false").lower() in ("1", "true", "yes", "on")


def _escape_query(name: str) -> str:
    return name.replace("\\", "\\\\").replace('"', '\\"')


def search_drug_info(drug_name: str) -> dict:
    if not PHARMA_EXTERNAL_API_ENABLED:
        return {
            "indications": "Внешний справочник отключён (PHARMA_EXTERNAL_API_ENABLED=false).",
            "contraindications": "Нет данных.",
            "interactions": "Нет данных.",
            "side_effects": "Нет данных.",
        }

    safe_name = _escape_query(drug_name.strip())
    params = {
        "search": f'openfda.brand_name:"{safe_name}"+openfda.generic_name:"{safe_name}"',
        "limit": 1,
    }

    try:
        response = requests.get(OPENFDA_URL, params=params, timeout=OPENFDA_TIMEOUT)
        response.raise_for_status()
        data = response.json()
        if "results" in data and data["results"]:
            result = data["results"][0]

            def get_text(field, default="Нет данных."):
                if field in result and isinstance(result[field], list):
                    return " ".join(result[field])
                return default

            return {
                "indications": get_text("indications_and_usage", "Информация о показаниях отсутствует."),
                "contraindications": get_text("contraindications", "Информация о противопоказаниях отсутствует."),
                "interactions": get_text("drug_interactions", "Информация о взаимодействиях отсутствует."),
                "side_effects": get_text("adverse_reactions", "Информация о побочных эффектах отсутствует."),
            }

        return {
            "indications": f"В базе openFDA не найдено инструкции для '{drug_name}'. Убедитесь, что название указано на английском языке.",
            "contraindications": "Нет данных.",
            "interactions": "Нет данных.",
            "side_effects": "Нет данных.",
        }

    except requests.exceptions.RequestException as e:
        logger.warning("openFDA request failed: %s", e.__class__.__name__)
        return {
            "indications": "Ошибка подключения к интернету.",
            "contraindications": "Нет данных.",
            "interactions": "Нет данных.",
            "side_effects": "Нет данных.",
        }


def search_disease_info(symptoms: str) -> dict:
    s = (symptoms or "").lower()
    if "температур" in s or "кашл" in s or "орви" in s:
        return {
            "diagnosis": "ОРВИ (Острая респираторная вирусная инфекция)",
            "medications": [{"name": "Paracetamol", "dosage": "500 мг 3 раза в день", "days": 5}],
        }
    if "ране" in s or "ранени" in s:
        return {
            "diagnosis": "Рваная рана мягких тканей",
            "medications": [{"name": "Amoxicillin", "dosage": "500 мг 3 раза в день", "days": 7}],
        }
    return {
        "diagnosis": "Не удалось определить (используйте модуль CDSS для точного поиска)",
        "medications": [],
    }