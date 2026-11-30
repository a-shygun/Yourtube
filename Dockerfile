FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_DEBUG=false
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data/media /data/uploads /data/static && DJANGO_SECRET_KEY=build-only-secret python manage.py collectstatic --noinput
EXPOSE 8081
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py sync_library && gunicorn yourtube.wsgi:application --bind 0.0.0.0:${PORT:-8081} --workers ${WEB_CONCURRENCY:-2} --timeout 3600"]
