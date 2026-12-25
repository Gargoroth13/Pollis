"""`python -m simulations.run [saída.json]`: refaz os resultados das propostas. Mesmas sementes, mesmo resultado."""
import json
import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "polis.settings")
    os.environ.setdefault("SECRET_KEY", "simulations")
    import django
    django.setup()                                          # as obras e o catálogo em vigor (definições, sem banco)
    from . import bonds, materials, military, politics
    out = {"materials": {"proposal": materials.report(materials.TABLE), "all_finished": materials.report(materials.UNIFORM)["circular"], "steel_at_level_2": materials.report(materials.STRUCTURAL_FROM_2)["circular"]},
           "military": military.run(), "politics": politics.run(), "bonds": bonds.run()}
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True)
    path = sys.argv[1] if len(sys.argv) > 1 else "docs/simulacoes/propostas.json"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(path)


if __name__ == "__main__":
    main()
