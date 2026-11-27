FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LTI_KEY_DIR=/data/lti_keys

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt && adduser -D app && mkdir -p /data/lti_keys && chown -R app /data
COPY . .
RUN SECRET_KEY=build python manage.py collectstatic --noinput -v 0

USER app
EXPOSE 8000
# Keep /data on a volume: the LTI keys must survive restarts, or every Canvas registration breaks.
VOLUME /data
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py generate_lti_keys && exec gunicorn lighthouse.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -"]
