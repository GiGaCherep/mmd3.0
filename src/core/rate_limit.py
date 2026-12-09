from collections import defaultdict
from datetime import datetime, timedelta
from fastapi import HTTPException, status
login_attempts = defaultdict(list)
MAX_ATTEMPTS = 5
BLOCK_TIME_MINUTES = 15

def check_login_rate_limit(client_ip: str):
    now = datetime.utcnow()
    attempts = [t for t in login_attempts[client_ip] if now - t < timedelta(minutes=BLOCK_TIME_MINUTES)]
    login_attempts[client_ip] = attempts
    if len(attempts) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Слишком много попыток входа. Попробуйте позже.")

def register_failed_login(client_ip: str):
    login_attempts[client_ip].append(datetime.utcnow())

def reset_login_attempts(client_ip: str):
    if client_ip in login_attempts: del login_attempts[client_ip]