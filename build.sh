#!/usr/bin/env bash
# Render Build Script for OUTR Exam System
set -o errexit

# Install dependencies (use trimmed production requirements)
pip install --upgrade pip
pip install -r requirements_deploy.txt

# Collect static files
python manage.py collectstatic --no-input

# Run database migrations
python manage.py migrate

# Create superuser from environment variables (if set)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput --username "$DJANGO_SUPERUSER_USERNAME" --email "${DJANGO_SUPERUSER_EMAIL:-admin@outr.ac.in}" || true
fi
