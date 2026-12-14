import requests

# База данных openFDA (США). Бесплатно, без ключа (лимит 240 запросов в минуту).
OPENFDA_URL = "https://api.fda.gov/drug/label.json"

def search_drug_info(drug_name: str) -> dict:
    """
    Ищет инструкцию к препарату в базе openFDA.
    """
    params = {
        "search": f'openfda.brand_name:"{drug_name}"+openfda.generic_name:"{drug_name}"',
        "limit": 1
    }

    try:
        response = requests.get(OPENFDA_URL, params=params, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if "results" in data and len(data["results"]) > 0:
                result = data["results"][0]
                
                def get_text(field, default="Нет данных."):
                    if field in result and isinstance(result[field], list):
                        return " ".join(result[field])
                    return default

                return {
                    "indications": get_text("indications_and_usage", "Информация о показаниях отсутствует."),
                    "contraindications": get_text("contraindications", "Информация о противопоказаниях отсутствует."),
                    "interactions": get_text("drug_interactions", "Информация о взаимодействиях отсутствует."),
                    "side_effects": get_text("adverse_reactions", "Информация о побочных эффектах отсутствует.")
                }
        
        return {
            "indications": f"В базе openFDA не найдено инструкции для '{drug_name}'. Убедитесь, что название указано на английском языке.",
            "contraindications": "Нет данных.",
            "interactions": "Нет данных.",
            "side_effects": "Нет данных."
        }

    except requests.exceptions.RequestException as e:
        return {
            "indications": f"Ошибка подключения к интернету: {e}",
            "contraindications": "Нет данных.",
            "interactions": "Нет данных.",
            "side_effects": "Нет данных."
        }

def search_disease_info(symptoms: str) -> dict:
    """
    Заглушка для поиска по симптомам (используется на странице /pharmacy/ai-search).
    Мы оставляем её для обратной совместимости, но теперь рекомендуем использовать CDSS.
    """
    symptoms_lower = symptoms.lower()
    if "температур" in symptoms_lower or "кашел" in symptoms_lower or "орви" in symptoms_lower:
        return {
            "diagnosis": "ОРВИ (Острая респираторная вирусная инфекция)",
            "medications": [{"name": "Paracetamol", "dosage": "500 мг 3 раза в день", "days": 5}]
        }
    elif "ране" in symptoms_lower or "ранени" in symptoms_lower:
        return {
            "diagnosis": "Рваная рана мягких тканей",
            "medications": [{"name": "Amoxicillin", "dosage": "500 мг 3 раза в день", "days": 7}]
        }
    return {"diagnosis": "Не удалось определить (используйте модуль CDSS для точного поиска)", "medications": []}