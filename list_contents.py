import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'api.settings')
django.setup()

from core.models import Content
for c in Content.objects.all():
    print(f"Name: {c.name} | Hash: {c.hash}")
