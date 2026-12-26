# Используем официальный образ Python
FROM python:3.11-slim

# Устанавливаем рабочую директорию внутри контейнера
WORKDIR /code

# Копируем requirements.txt и устанавливаем зависимости
# (делаем это ДО копирования кода, чтобы кэш Docker работал быстрее)
COPY ./requirements.txt /code/requirements.txt
RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

# Копируем ВСЕ файлы проекта в контейнер
COPY . /code

# Если у тебя есть папки (например, templates/ или static/), они тоже скопируются
# COPY ./templates /code/templates
# COPY ./static /code/static

# Запускаем uvicorn
# Важно: если main.py лежит в корне, пишем "main:app"
# Если в папке app/, пишем "app.main:app"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]