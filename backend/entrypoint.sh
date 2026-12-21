#!/bin/bash
set -e

# Apply database migrations
echo "Applying database migrations..."
python manage.py migrate --noinput

# Start server based on environment
if [ "$ENVIRONMENT" = "production" ]; then
  echo "Collecting static files..."
  python manage.py collectstatic --noinput

  echo "Starting Gunicorn for production..."
  exec gunicorn api.wsgi:application --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-3}" --timeout 120 --no-control-socket
else
  echo "Starting Django development server with hot reload..."
  exec python manage.py runserver 0.0.0.0:8000
fi
