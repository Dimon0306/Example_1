# math_logic.py
import random


def generate_problem():
    """
    Генерирует пример на сложение или вычитание с числами от 0 до 10.
    Результат всегда неотрицательный.
    """
    num1 = random.randint(0, 10)
    num2 = random.randint(0, 10)
    operation = random.choice(['+', '-'])

    # Чтобы не было отрицательных результатов
    if operation == '-' and num1 < num2:
        num1, num2 = num2, num1

    correct_answer = num1 + num2 if operation == '+' else num1 - num2
    question = f"{num1} {operation} {num2} = ?"

    return {
        "question": question,
        "answer": correct_answer,
        "problem_id": random.randint(10000, 99999)
    }