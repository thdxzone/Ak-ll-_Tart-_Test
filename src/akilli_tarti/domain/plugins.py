import importlib
import pkgutil


def import_submodules(package_name: str) -> None:
    """Paketteki tüm modülleri içe aktarır; modüller kendilerini registry'e kaydeder."""
    package = importlib.import_module(package_name)
    for module in pkgutil.iter_modules(package.__path__):
        importlib.import_module(f"{package_name}.{module.name}")
