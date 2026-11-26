from django.contrib.postgres.operations import CreateExtension
from django.db import migrations


class Migration(migrations.Migration):
    """pgRouting must exist in every database Django creates, including the pytest test DB."""

    initial = True

    dependencies = []

    operations = [
        CreateExtension("postgis"),
        CreateExtension("pgrouting"),
    ]
