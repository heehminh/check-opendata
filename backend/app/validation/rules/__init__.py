"""이 패키지의 모든 모듈을 import 해 @register 된 규칙을 등록한다."""

import importlib
import pkgutil

for _mod in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_mod.name}")
