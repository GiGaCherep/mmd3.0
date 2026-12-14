import os
import requests
import hashlib
import time
from sqlalchemy.orm import Session
from models import Medication

SHOWAPI_APPID = os.getenv("SHOWAPI_APPID")
SHOWAPI_SIGN = os.getenv("SHOWAPI_SIGN")

# Локальный словарь (fallback)
SYMPTOM_DB = {
    "температур": ["ОРВИ", "Грипп", "Ангина"],
    "кашел": ["ОРВИ", "Бронхит", "Пневмония"],
    "голов": ["Мигрень", "Гипертония", "ОРВИ"],
    "живот": ["Отравление", "Гастрит", "Аппендицит"],
    "ранени": ["Рваная рана", "Огнестрельное ранение", "Ожог"],
    "кровотеч": ["Кровотечение", "Рваная рана"],
    "понос": ["Отравление", "Кишечная инфекция"],
    "рвот": ["Отравление", "Кишечная инфекция"],
    "боль в груди": ["Стенокардия", "Инфаркт"],
}

URGENT_MEDS = {
    "Отравление": ["Активированный уголь", "Регидрон"],
    "Рваная рана": ["Перекись водорода", "Хлоргексидин", "Анальгин"],
    "Огнестрельное ранение": ["Трамадол", "Цефтриаксон", "Перекись водорода"],
    "Аллергия": ["Супрастин", "Адреналин"],
    "Инфаркт": ["Нитроглицерин", "Аспирин"],
}

def _call_showapi(symptoms: str) -> list[str]:
    """Запрос к ShowAPI для получения диагнозов."""
    if not SHOWAPI_APPID or not SHOWAPI_SIGN:
        return []
    
    # Пример эндпоинта ShowAPI для симптомов (требует уточнения по документации ShowAPI)
    url = "https://route.showapi.com/1253-1" 
    params = {
        "showapi_appid": SHOWAPI_APPID,
        "showapi_timestamp": str(int(time.time())),
        "showapi_sign": hashlib.md5((SHOWAPI_SIGN + str(int(time.time()))).encode()).hexdigest(),
        "keyword": symptoms
    }
    
    try:
        response = requests.get(url, params=params, timeout=5)
        if response.status_code == 200:
            data = response.json()
            # Предполагаемый парсинг (зависит от реальной структуры ответа ShowAPI)
            # В реальности тут нужно пройтись по data['showapi_res_body']['list']
            if "showapi_res_body" in data and "list" in data["showapi_res_body"]:
                return [item["name"] for item in data["showapi_res_body"]["list"]]
    except Exception as e:
        print(f"Ошибка ShowAPI: {e}")
    return []

def search_diagnoses(symptoms: str) -> list[str]:
    """Поиск диагнозов: сначала ShowAPI, потом локальная база."""
    # 1. Пробуем API
    api_diagnoses = _call_showapi(symptoms)
    if api_diagnoses:
        return api_diagnoses

    # 2. Fallback на локальный словарь
    symptoms_lower = symptoms.lower()
    found = set()
    for key, diagnoses in SYMPTOM_DB.items():
        if key in symptoms_lower:
            found.update(diagnoses)
    return list(found) if found else ["Не удалось определить (требуется осмотр)"]

def search_medications_for_diagnosis(diagnosis: str, db: Session) -> list[dict]:
    """Ищет препараты: сначала в БД, потом в заготовках."""
    results = []
    
    local_meds = db.query(Medication).filter(
        Medication.indications.ilike(f"%{diagnosis}%")
    ).all()
    
    for m in local_meds:
        results.append({
            "id": m.id, "name": m.name, "dosage": m.dosage or "по инструкции",
            "in_stock": m.current_stock > 0, "is_local": True
        })
    
    if not results and diagnosis in URGENT_MEDS:
        for med_name in URGENT_MEDS[diagnosis]:
            existing = db.query(Medication).filter(Medication.name.ilike(f"%{med_name}%")).first()
            results.append({
                "id": existing.id if existing else None, "name": med_name, "dosage": "по инструкции",
                "in_stock": existing.current_stock > 0 if existing else False, "is_local": bool(existing)
            })
    return results