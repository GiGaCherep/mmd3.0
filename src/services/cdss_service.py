import hashlib
import logging
import os
import re
import threading
import time

import requests
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from models import Medication

load_dotenv()

logger = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


SHOWAPI_APPID = (os.getenv("SHOWAPI_APPID") or "").strip()
SHOWAPI_SIGN = (os.getenv("SHOWAPI_SIGN") or "").strip()
SHOWAPI_URL = os.getenv("SHOWAPI_URL", "https://route.showapi.com/1253-1")
SHOWAPI_TIMEOUT = _env_float("SHOWAPI_TIMEOUT", 5.0)

CDSS_EXTERNAL_API_ENABLED = os.getenv("CDSS_EXTERNAL_API_ENABLED", "false").lower() in ("1", "true", "yes", "on")

CACHE_TTL_SECONDS = max(1, _env_int("CDSS_CACHE_TTL", 600))
MAX_DIAGNOSES = 5
MAX_CACHE_ENTRIES = max(1, _env_int("CDSS_MAX_CACHE_ENTRIES", 500))

_cache_lock = threading.Lock()
_diagnoses_cache: dict[str, tuple[float, list[str]]] = {}

_PUNCT_RE = re.compile(r"[^\w\s]")

SYMPTOM_DB = {
    "температур": ["ОРВИ", "Грипп", "Ангина"],
    "кашл": ["ОРВИ", "Бронхит", "Пневмония"],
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


def _normalize(text: str) -> str:
    s = (text or "").strip().lower().replace("ё", "е")
    s = _PUNCT_RE.sub(" ", s)
    return " ".join(s.split())


def is_external_api_enabled() -> bool:
    return CDSS_EXTERNAL_API_ENABLED and bool(SHOWAPI_APPID) and bool(SHOWAPI_SIGN)


def _showapi_enabled() -> bool:
    return is_external_api_enabled()


def _build_showapi_sign(ts: str) -> str:
    return hashlib.md5(f"{SHOWAPI_APPID}{SHOWAPI_SIGN}{ts}".encode("utf-8")).hexdigest()


def _call_showapi(symptoms: str) -> list[str]:
    if not _showapi_enabled():
        return []

    ts = str(int(time.time()))
    params = {
        "showapi_appid": SHOWAPI_APPID,
        "showapi_timestamp": ts,
        "showapi_sign": _build_showapi_sign(ts),
        "keyword": symptoms,
    }

    try:
        response = requests.get(SHOWAPI_URL, params=params, timeout=SHOWAPI_TIMEOUT)
        if response.status_code == 404:
            return []
        response.raise_for_status()
        data = response.json()
        if data.get("showapi_res_code") not in (0, "0", None):
            logger.warning("ShowAPI returned error code: %s", data.get("showapi_res_code"))
            return []

        items = (data.get("showapi_res_body") or {}).get("list") or []
        names: list[str] = []
        for item in items:
            if isinstance(item, dict):
                name = (item.get("name") or "").strip()
                if name:
                    names.append(name)

        seen: set[str] = set()
        unique: list[str] = []
        for name in names:
            if name not in seen:
                seen.add(name)
                unique.append(name)
        return unique[:MAX_DIAGNOSES]

    except requests.exceptions.RequestException as e:
        logger.warning("ShowAPI request failed: %s", e.__class__.__name__)
    except Exception:
        logger.exception("ShowAPI unexpected error")
    return []


def _local_diagnoses(symptoms_norm: str) -> list[str]:
    found: set[str] = set()
    for key, diagnoses in SYMPTOM_DB.items():
        if key in symptoms_norm:
            found.update(diagnoses)
    return sorted(found)[:MAX_DIAGNOSES]


def search_diagnoses(symptoms: str) -> list[str]:
    norm = _normalize(symptoms)
    if not norm:
        return ["Не удалось определить (требуется осмотр)"]

    now = time.time()
    with _cache_lock:
        entry = _diagnoses_cache.get(norm)
        if entry and now - entry[0] < CACHE_TTL_SECONDS:
            return list(entry[1])

    if CDSS_EXTERNAL_API_ENABLED and not _showapi_enabled():
        logger.info("CDSS external API enabled but credentials are missing — using local dictionary")

    api_diagnoses = _call_showapi(symptoms.strip())
    result = api_diagnoses if api_diagnoses else _local_diagnoses(norm)
    if not result:
        result = ["Не удалось определить (требуется осмотр)"]

    with _cache_lock:
        if len(_diagnoses_cache) >= MAX_CACHE_ENTRIES:
            oldest_key = min(_diagnoses_cache.items(), key=lambda kv: kv[1][0])[0]
            _diagnoses_cache.pop(oldest_key, None)
        _diagnoses_cache[norm] = (now, list(result))

    return result


def _safe_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_medications_for_diagnosis(diagnosis: str, db: Session) -> list[dict]:
    results: list[dict] = []
    diag = (diagnosis or "").strip()
    if not diag:
        return results

    pattern = f"%{_safe_like(diag)}%"
    local_meds = (
        db.query(Medication)
        .filter(Medication.indications.ilike(pattern, escape="\\"))
        .order_by(Medication.name)
        .all()
    )

    seen_ids: set[int] = set()
    for m in local_meds:
        results.append({
            "id": m.id,
            "name": m.name,
            "dosage": m.dosage or "по инструкции",
            "in_stock": (m.current_stock or 0) > 0,
            "is_local": True,
        })
        seen_ids.add(m.id)

    if not results and diag in URGENT_MEDS:
        for med_name in URGENT_MEDS[diag]:
            existing = (
                db.query(Medication)
                .filter(Medication.name.ilike(f"%{_safe_like(med_name)}%", escape="\\"))
                .first()
            )
            if existing and existing.id in seen_ids:
                continue
            results.append({
                "id": existing.id if existing else None,
                "name": existing.name if existing else med_name,
                "dosage": existing.dosage if existing and existing.dosage else "по инструкции",
                "in_stock": ((existing.current_stock or 0) > 0) if existing else False,
                "is_local": bool(existing),
            })

    seen_names: set[str] = set()
    unique: list[dict] = []
    for r in results:
        key = r["name"].strip().lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        unique.append(r)

    return unique