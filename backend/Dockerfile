FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1
WORKDIR /app

RUN apt-get update \
    && apt-get install -y build-essential libpq-dev curl ffmpeg netcat-openbsd libmagic1 \
    && rm -rf /var/lib/apt/lists/*

COPY ./requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/requirements.txt

COPY . /app

# Make scripts executable
RUN chmod +x /app/entrypoint.sh /app/celery_entrypoint.sh /app/run_tests.sh

# Run validation tests (optional, can be disabled with --build-arg SKIP_TESTS=true)
ARG SKIP_TESTS=false
RUN if [ "$SKIP_TESTS" = "false" ]; then \
    AWS_EC2_METADATA_DISABLED=true python manage.py test core agent --noinput; \
    else \
    echo "⏭️  Skipping tests (SKIP_TESTS=true)"; \
    fi

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
