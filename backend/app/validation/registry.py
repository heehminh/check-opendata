from app.validation.base import Rule

_RULES: dict[str, type[Rule]] = {}


def register(cls: type[Rule]) -> type[Rule]:
    if cls.code in _RULES:
        raise ValueError(f"중복된 규칙 코드: {cls.code}")
    _RULES[cls.code] = cls
    return cls


def all_rules() -> list[Rule]:
    import app.validation.rules  # noqa: F401  규칙 모듈 로드

    return [cls() for _, cls in sorted(_RULES.items())]
