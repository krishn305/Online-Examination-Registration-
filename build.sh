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
