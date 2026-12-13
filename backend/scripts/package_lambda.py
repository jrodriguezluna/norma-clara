"""Empaqueta el código de Lambda sin Docker (Req. 20.2).

Crea `.build/lambda/` con:
  - norma/, handlers/ y samples/ (los PDFs del modo demo),
  - las dependencias de `backend/requirements.txt` instaladas con wheels
    `manylinux` para x86_64 y Python 3.13 (PyMuPDF trae sus binarios C).

Después verifica que pytest, hypothesis y moto no quedaron en el paquete.
`template.yaml` apunta su CodeUri a esta carpeta; como no contiene
requirements.txt, `sam build` solo la copia.

Uso:
    python backend/scripts/package_lambda.py
    sam build && sam deploy --guided
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
OUT = ROOT / ".build" / "lambda"
FORBIDDEN = ("pytest", "_pytest", "hypothesis", "moto", "uvicorn")
# Funciones de template.yaml que usan este paquete (objetivos build-<LogicalId>).
FUNCTIONS = ("ApiFunction", "IngestFunction")
# Binarios nativos sin los que la Lambda no arranca (globs relativos al paquete).
NATIVE_GLOBS = (
    "pydantic_core/_pydantic_core*.so",
    "pymupdf/*.so",
    "rapidfuzz/*.so",
)
PIP_ARGS = [
    "--platform", "manylinux2014_x86_64",
    "--platform", "manylinux_2_28_x86_64",
    "--implementation", "cp",
    "--python-version", "3.13",
    "--only-binary=:all:",
    "--upgrade",
]


def render_makefile() -> str:
    """Makefile para `sam build` (BuildMethod: makefile): copia sin filtrar *.so."""
    checks = "".join(
        f'\t@ls "$(ARTIFACTS_DIR)"/{glob} >/dev/null 2>&1 || '
        f'{{ echo "ERROR: falta {glob} en $(ARTIFACTS_DIR)" >&2; exit 1; }}\n'
        for glob in NATIVE_GLOBS
    )
    targets = " ".join(f"build-{name}" for name in FUNCTIONS)
    return (
        "# Generado por backend/scripts/package_lambda.py; no editar.\n"
        f".PHONY: {targets}\n"
        f"{targets}:\n"
        '\tcp -R . "$(ARTIFACTS_DIR)"\n'
        '\trm -f "$(ARTIFACTS_DIR)/Makefile"\n'
        f"{checks}"
    )
def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "tests")
    shutil.copytree(BACKEND / "norma", OUT / "norma", ignore=ignore)
    shutil.copytree(BACKEND / "handlers", OUT / "handlers", ignore=ignore)
    shutil.copytree(ROOT / "samples", OUT / "samples", ignore=shutil.ignore_patterns("*.md", "*.json"))

    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "-r", str(BACKEND / "requirements.txt"),
         "--target", str(OUT), *PIP_ARGS],
        check=True,
    )

    leaked = [name for name in FORBIDDEN if (OUT / name).exists()]
    if leaked:
        raise SystemExit(f"ERROR: dependencias de prueba en el paquete: {leaked}")
    missing = [glob for glob in NATIVE_GLOBS if not list(OUT.glob(glob))]
    if missing:
        raise SystemExit(f"ERROR: faltan binarios nativos en el paquete: {missing}")
    (OUT / "Makefile").write_text(render_makefile())
    size_mb = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    if size_mb > 250:
        raise SystemExit(f"ERROR: el paquete pesa {size_mb:.0f} MB (> 250 MB de Lambda)")
    print(f"Paquete listo en {OUT.relative_to(ROOT)} ({size_mb:.0f} MB, sin dependencias de prueba)")


if __name__ == "__main__":
    main()
