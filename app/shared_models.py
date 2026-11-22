"""CyModelHub integration for this Tool’s model catalogue."""
from cytools_core.model_assets import ModelAssets, discovered, package

assets = ModelAssets()


def detect_local_models():
    from aichat import catalog
    return [record for key, info in catalog.kinds().items()
            if (record := discovered(catalog.private_directory(key), catalog.hub_package(key, info)))]
