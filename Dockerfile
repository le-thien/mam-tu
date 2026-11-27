FROM python:3.13-slim

WORKDIR /app

RUN pip install --no-cache-dir pillow requests

COPY backend ./backend
COPY frontend ./frontend
COPY migrations ./migrations
COPY run.py ./run.py

ENV APP_ENV=production
ENV PORT=8080

EXPOSE 8080

CMD ["python3", "run.py"]

