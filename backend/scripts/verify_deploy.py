"""Verificación posterior al despliegue (Req. 20.7). Solo lectura por defecto.

Comprueba:
  1. `import fitz` en Lambda: GET {ApiUrl}/api/health devuelve la versión de PyMuPDF.
  2. GET {ApiUrl}/api/radar comprueba la lectura de DynamoDB desde Lambda.
  3. SES: la identidad remitente y cada `owner_email` de las fuentes están verificadas.
  4. Opcional: Bedrock valida el Tool Schema con credenciales del operador, no de Lambda.

Uso:
    python backend/scripts/verify_deploy.py --stack-name norma-clara [--region us-east-1]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import boto3  # noqa: E402

from norma.analysis.base import AnalysisRequest  # noqa: E402
from norma.analysis.bedrock_client import BedrockAnalyzer  # noqa: E402
from norma.core.deadline import Deadline  # noqa: E402
from norma.core.diff_engine import Hunk  # noqa: E402
from norma.models import TeamProfile, WatchSource  # noqa: E402


def stack_outputs(cf, stack: str) -> dict[str, str]:
    desc = cf.describe_stacks(StackName=stack)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in desc.get("Outputs", [])}


def check_lambda(api_url: str) -> tuple[bool, str]:
    with urllib.request.urlopen(f"{api_url}/api/health", timeout=30) as resp:  # noqa: S310 - URL del stack
        data = json.loads(resp.read())
    ok = data.get("status") == "ok" and bool(data.get("pymupdf")) and data.get("app_mode") == "aws"
    return ok, f"PyMuPDF {data.get('pymupdf')} en Lambda ({data.get('app_mode')}/{data.get('bedrock_mode')})"


def check_radar(api_url: str) -> tuple[bool, str]:
    with urllib.request.urlopen(f"{api_url}/api/radar", timeout=30) as resp:  # noqa: S310 - URL del stack
        sources = json.loads(resp.read()).get("sources")
    if not isinstance(sources, list):
        return False, "Respuesta del Radar inválida"
    return True, f"Lambda leyó DynamoDB: {len(sources)} fuente(s)"


def check_bedrock(model_id: str, region: str) -> tuple[bool, str]:
    source = WatchSource(source_id="verify", name="Prueba", agency="Aduanas", domain="ADUANA",
                         source_url="https://www.aduana.cl", connector_type="MANUAL",
                         team_profile=TeamProfile(company_role="Importador"))
    hunk = Hunk(removed_text="otorgándole un plazo de 5 días hábiles", added_text="otorgándole un plazo de 2 días hábiles",
                page_v1=1, page_v2=1)
    req = AnalysisRequest(source=source, v1_label="v1", v2_label="v2", v1_page_count=1, v2_page_count=1,
                          hunks=[hunk], sha_v1="a", sha_v2="b")
    result = BedrockAnalyzer(model_id, region=region).analyze(req, Deadline(60))
    return True, f"{model_id}: is_substantive_change={result.analysis.is_substantive_change}, severity={result.analysis.severity}"


def identity_candidates(address: str) -> list[str]:
    """La dirección y cada dominio que la contiene (a@x.y.cl -> a@x.y.cl, x.y.cl, y.cl)."""
    if "@" not in address:
        return [address]
    domain = address.split("@", 1)[1]
    parts = domain.split(".")
    return [address] + [".".join(parts[i:]) for i in range(len(parts) - 1)]


def _verified(sesv2, identity: str) -> bool:
    try:
        return bool(sesv2.get_email_identity(EmailIdentity=identity).get("VerifiedForSendingStatus"))
    except sesv2.exceptions.NotFoundException:
        return False


def check_ses(sesv2, identities: list[str]) -> tuple[bool, str]:
    """Una dirección cuenta como verificada si lo está ella o alguno de sus dominios."""
    lines, ok = [], True
    for ident in identities:
        via = next((c for c in identity_candidates(ident) if _verified(sesv2, c)), None)
        ok &= via is not None
        if via is None:
            lines.append(f"{ident}: NO verificada")
        elif via == ident:
            lines.append(f"{ident}: verificada")
        else:
            lines.append(f"{ident}: verificada vía dominio {via}")
    return ok, "; ".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stack-name", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--model-id", default="us.anthropic.claude-sonnet-4-6")
    parser.add_argument("--sender", default=None, help="Identidad SES remitente (por defecto SES_SENDER de la Lambda)")
    parser.add_argument("--check-bedrock", action="store_true", help="Invoca el modelo con las credenciales del operador (puede generar costo)")
    args = parser.parse_args()

    outputs = stack_outputs(boto3.client("cloudformation", region_name=args.region), args.stack_name)
    lam = boto3.client("lambda", region_name=args.region)
    env = lam.get_function_configuration(FunctionName=outputs["ApiFunctionName"])["Environment"]["Variables"]
    sender = args.sender or env.get("SES_SENDER", "")
    ddb = boto3.resource("dynamodb", region_name=args.region)
    owners = sorted({
        i.get("team_profile", {}).get("owner_email")
        for i in ddb.Table(outputs["WatchSourcesTableName"]).scan().get("Items", [])
        if i.get("source_id") != "__meta__" and i.get("team_profile", {}).get("owner_email")
    })

    api_url = outputs["ApiUrl"].rstrip("/")
    checks = [
        ("Lambda + PyMuPDF", lambda: check_lambda(api_url)),
        ("Lambda -> DynamoDB (Radar)", lambda: check_radar(api_url)),
        ("Identidades SES", lambda: check_ses(boto3.client("sesv2", region_name=args.region), [sender, *owners])),
    ]
    if args.check_bedrock:
        checks.append(("Operador -> Bedrock (Tool Schema)", lambda: check_bedrock(env.get("BEDROCK_MODEL_ID", args.model_id), args.region)))
    else:
        print("[OMITIDO] Operador -> Bedrock: usar --check-bedrock para habilitar la llamada")
    print("[NO VERIFICADO] Lambda -> Bedrock: requiere una revisión controlada y una traza con Converse")
    failed = 0
    for name, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 - se informa y se continúa
            ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        failed += not ok
        print(f"[{'OK' if ok else 'FALLA'}] {name}: {detail}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
