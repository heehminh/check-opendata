from app.core.config import get_settings
from app.sources.base import DataSource
from app.sources.korail import KorailSource

_SOURCES = {KorailSource.name: KorailSource}


def create_source(name: str) -> DataSource:
    return _SOURCES[name](get_settings())


def source_names() -> list[str]:
    return list(_SOURCES)
