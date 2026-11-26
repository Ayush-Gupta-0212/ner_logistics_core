from django.db import migrations


class Migration(migrations.Migration):
    """Global, gap-tolerant sequence numbering every realtime event (the `seq` in docs/contracts/ws-events.md)."""

    initial = True
    dependencies = []

    operations = [
        migrations.RunSQL(
            "CREATE SEQUENCE IF NOT EXISTS realtime_event_seq",
            reverse_sql="DROP SEQUENCE IF EXISTS realtime_event_seq",
        ),
    ]
