from ai_companion.domain.health import HealthStatus


def get_health(*, version: str, database_dialect: str) -> HealthStatus:
    return HealthStatus(status="ok", version=version, database_dialect=database_dialect)
