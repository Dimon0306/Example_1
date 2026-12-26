from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from models import engine, SessionLocal, User, Transaction, Base
from math_logic import generate_problem
import hashlib
import time
import asyncio
import json

# Создаем таблицы
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Speed Math Battle")

# Разрешаем CORS (чтобы работали запросы с разных устройств)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Раздаем статические файлы (html, css, js)
app.mount("/static", StaticFiles(directory="."), name="static")

active_problems = {}

# === МЕНЕДЖЕР НАБЛЮДЕНИЯ (WEBSOCKET) ===
class GlobalObserverManager:
    def __init__(self):
        self.observers = [] 

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.observers.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.observers:
            self.observers.remove(websocket)

    async def broadcast_to_observers(self, event: dict):
        dead_connections = []
        for ws in self.observers:
            try:
                await ws.send_json(event)
            except Exception:
                dead_connections.append(ws)
        
        for ws in dead_connections:
            self.disconnect(ws)

manager = GlobalObserverManager()

# === ЭНДПОИНТЫ ===

@app.get("/")
def read_root():
    return FileResponse("index.html")

# 1. ВАЖНО: Этот эндпоинт должен быть здесь!
@app.websocket("/ws/observe-all")
async def websocket_observe_all(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Просто держим соединение открытым
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)

# 2. Эндпоинт для приема данных от ребенка
@app.post("/live-event/")
async def live_event_endpoint(username: str, event: dict):
    await manager.broadcast_to_observers({
        "username": username,
        "timestamp": time.time(),
        **event 
    })
    return {"status": "ok"}

# 3. Выдача задачи (с уведомлением родителя)
@app.get("/get-problem/")
async def get_problem(username: str):
    problem = generate_problem()
    
    active_problems[problem["problem_id"]] = {
        "answer": problem["answer"],
        "username": username,
        "issued_at": time.time()
    }
    
    asyncio.create_task(manager.broadcast_to_observers({
        "username": username,
        "type": "new_problem",
        "question": problem["question"],
        "problem_id": problem["problem_id"]
    }))

    return {"question": problem["question"], "problem_id": problem["problem_id"]}

# --- ОСТАЛЬНЫЕ ВАШИ ФУНКЦИИ (Register, Submit, Withdraw, History) ---
# Убедитесь, что они тоже есть в файле ниже!

class UserCreate(BaseModel):
    username: str
    password: str

class AnswerSubmit(BaseModel):
    problem_id: int
    answer: int
    start_time: float
    end_time: float

class WithdrawRequest(BaseModel):
    amount: float
    account_details: str

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def calculate_score(seconds: float):
    if seconds < 15: return 5.0, "🚀 Молния!"
    elif seconds < 30: return 3.0, "⚡ Быстро"
    elif seconds < 60: return 1.0, "👍 Норм"
    else: return 0.5, "🐢 Медленно"

@app.post("/register/")
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Имя пользователя уже занято")
    new_user = User(username=user.username, hashed_password=hash_password(user.password), balance=0.0)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"msg": "Пользователь создан", "user_id": new_user.id}

@app.get("/user/{username}")
def get_user(username: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    return {"username": user.username, "balance": user.balance}

@app.post("/submit-answer/")
def submit_answer(submission: AnswerSubmit, username: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if submission.problem_id not in active_problems:
        raise HTTPException(status_code=400, detail="Пример не найден или устарел.")
    
    problem_data = active_problems[submission.problem_id]
    if problem_data["username"] != username:
        raise HTTPException(status_code=400, detail="Этот пример не ваш")

    correct_answer = problem_data["answer"]
    duration = submission.end_time - submission.start_time
    if duration < 0: duration = 0

    if submission.answer != correct_answer:
        error_transaction = Transaction(
            username=username, type="error", amount=0.0,
            description=f"❌ Ошибка: ответ {submission.answer}, правильно {correct_answer} ({duration:.1f}с)",
            solve_time=duration
        )
        db.add(error_transaction)
        db.commit()
        del active_problems[submission.problem_id]
        return {"status": "wrong", "correct_answer": correct_answer, "message": "Неправильно!"}

    score, label = calculate_score(duration)
    user.balance += score
    transaction = Transaction(
        username=username, type="earn", amount=score,
        description=f"✅ Решил за {duration:.1f}с ({label})", solve_time=duration
    )
    db.add(transaction)
    db.commit()
    del active_problems[submission.problem_id]
    return {"status": "success", "new_balance": user.balance, "reward": score, "time": f"{duration:.1f}с", "label": label}

@app.post("/withdraw/")
def withdraw(request: WithdrawRequest, username: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user: raise HTTPException(status_code=404, detail="Пользователь не найден")
    if user.balance < request.amount: raise HTTPException(status_code=400, detail="Недостаточно средств")
    if request.amount < 10: raise HTTPException(status_code=400, detail="Минимальная сумма вывода — 10 бонусов")

    user.balance -= request.amount
    user.withdrawal_account = request.account_details
    transaction = Transaction(username=username, type="withdraw", amount=-request.amount, description=f"Вывод на {request.account_details}")
    db.add(transaction)
    db.commit()
    return {"msg": "Вывод успешно произошел", "remaining_balance": user.balance, "withdrawn_amount": request.amount}

@app.get("/history/{username}")
def get_history(username: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user: raise HTTPException(status_code=404, detail="Пользователь не найден")
    transactions = db.query(Transaction).filter(Transaction.username == username).order_by(Transaction.created_at.desc()).all()
    return [
        {"id": t.id, "type": t.type, "amount": t.amount, "description": t.description, "solve_time": t.solve_time, "date": t.created_at.strftime("%d.%m.%Y %H:%M")}
        for t in transactions
    ]