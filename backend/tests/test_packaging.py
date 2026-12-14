"""El empaquetado de Lambda conserva los binarios nativos (Req. 20.2)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import package_lambda  # noqa: E402

TEMPLATE = Path(__file__).resolve().parents[2] / "template.yaml"


class _CfnLoader(yaml.SafeLoader):
    """Lee template.yaml ignorando las etiquetas !Ref, !Sub, !GetAtt..."""


_CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _functions() -> dict:
    resources = yaml.load(TEMPLATE.read_text(), Loader=_CfnLoader)["Resources"]
    return {k: v for k, v in resources.items() if v["Type"] == "AWS::Serverless::Function"}


def test_every_function_uses_makefile_build():
    # python_pip excluye *.so al copiar el CodeUri; todas las funciones deben usar makefile.
    functions = _functions()
    assert functions
    for name, resource in functions.items():
        assert resource.get("Metadata", {}).get("BuildMethod") == "makefile", name
    assert set(functions) == set(package_lambda.FUNCTIONS)


def test_makefile_copies_native_binaries(tmp_path: Path):
    src = tmp_path / "src"
    for glob in package_lambda.NATIVE_GLOBS:
        so = src / glob.replace("*", "_x")
        so.parent.mkdir(parents=True, exist_ok=True)
        so.write_bytes(b"\x7fELF")
    (src / "handlers").mkdir()
    (src / "handlers" / "api_handler.py").write_text("handler = None\n")
    (src / "Makefile").write_text(package_lambda.render_makefile())

    for name in package_lambda.FUNCTIONS:
        out = tmp_path / f"out-{name}"
        out.mkdir()
        subprocess.run(["make", f"build-{name}", f"ARTIFACTS_DIR={out}"], cwd=src, check=True)
        assert (out / "handlers" / "api_handler.py").exists()
        assert not (out / "Makefile").exists()
        for glob in package_lambda.NATIVE_GLOBS:
            assert list(out.glob(glob)), glob


def test_makefile_fails_without_native_binaries(tmp_path: Path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "Makefile").write_text(package_lambda.render_makefile())
    out = tmp_path / "out"
    out.mkdir()
    result = subprocess.run(
        ["make", "build-ApiFunction", f"ARTIFACTS_DIR={out}"], cwd=src, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert "pydantic_core" in result.stderr


def test_both_functions_can_send_the_notice():
    """Req. 41.14: variables del Aviso en Globals y ses:SendEmail también en la ingesta."""
    template = yaml.load(TEMPLATE.read_text(), Loader=_CfnLoader)
    env = template["Globals"]["Function"]["Environment"]["Variables"]
    assert {"SES_SENDER", "DAILY_NOTICE_CAP", "APP_URL"} <= set(env)
    assert template["Parameters"]["DailyNoticeCap"]["Default"] == 10
    for name, fn in _functions().items():
        statements = [s for p in fn["Properties"]["Policies"] if p and "Statement" in p for s in p["Statement"]]
        ses = [s for s in statements if s.get("Action") == "ses:SendEmail"]
        assert len(ses) == 1 and len(ses[0]["Resource"]) == 2, name  # solo remitente y OwnerEmail
        assert any(p and "S3CrudPolicy" in p for p in fn["Properties"]["Policies"]), name  # copia en outbox/
