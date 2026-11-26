import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("ner_logistics")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
