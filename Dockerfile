# Используем готовый образ с Chrome
FROM selenium/standalone-chrome:latest

# Устанавливаем Python
USER root
RUN apt-get update && apt-get install -y python3 python3-pip
RUN pip3 install python-telegram-bot==20.7 selenium==4.16.0

# Копируем код бота
WORKDIR /app
COPY . .

# Переключаемся на обычного пользователя
USER 1200

# Запускаем бота
CMD ["python3", "bot.py"]