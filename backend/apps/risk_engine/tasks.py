import logging

from celery import shared_task

from apps.gis_network.models import CorridorSection

from .services import compute_risk, fetch_open_meteo

log = logging.getLogger(__name__)


@shared_task(name="risk_engine.refresh")
def refresh_risk(fetch_weather: bool = True):
    """Hourly: fetch live rainfall (if online) and re-score every section. Offline, it scores the last known weather."""
    if fetch_weather:
        try:
            fetch_open_meteo(CorridorSection.objects.all(), log=log.info)
        except Exception as exc:  # offline at the venue is expected; keep scoring with what we have
            log.warning("Open-Meteo fetch failed, scoring with the last known weather: %s", exc)
    return len(compute_risk(log=log.info))
