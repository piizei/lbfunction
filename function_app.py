import json
import logging
import os
import re
from typing import Any

import azure.functions as func
import requests
from azure.identity import DefaultAzureCredential


app = func.FunctionApp()


def _get_env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.getenv(name, default)
    if required and not val:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return val or ""


def _arm_delete(resource_id: str, api_version: str) -> tuple[int, str]:
    credential = DefaultAzureCredential(exclude_interactive_browser_credential=False)
    token = credential.get_token("https://management.azure.com/.default").token
    url = f"https://management.azure.com{resource_id}?api-version={api_version}"
    headers = {"Authorization": f"Bearer {token}"}
    resp = requests.delete(url, headers=headers, timeout=60)
    try:
        body = resp.text
    except Exception:
        body = ""
    return resp.status_code, body


@app.function_name(name="onArmWriteSuccess")
@app.event_grid_trigger(arg_name="event")
def on_arm_write_success(event: func.EventGridEvent) -> None:
    logger = logging.getLogger("lb-cleanup")
    target_id = _get_env("LB_RULE_RESOURCE_ID", required=True)
    api_version = _get_env("LB_RULE_API_VERSION", default="2022-09-01")

    data: dict[str, Any] = event.get_json()
    subject: str = event.subject

    if subject != target_id:
        logger.info("Event subject does not exactly match target. subject=%s target=%s", subject, target_id)
        return

    # Defensive: ensure the subject looks like a write success on the target rule
    op_name = data.get("operationName") or data.get("operationName", "")
    logger.info("Processing ARM event: subject=%s operation=%s", subject, op_name)

    status, body = _arm_delete(target_id, api_version)
    if status in (200, 202, 204):
        logger.info("Deleted LB rule: %s (status=%s)", target_id, status)
        return
    if status == 404:
        logger.info("LB rule already gone (idempotent): %s", target_id)
        return

    logger.error("Failed to delete LB rule %s (status=%s, body=%s)", target_id, status, body)
    raise RuntimeError(f"Failed to delete LB rule, status={status}")


@app.function_name(name="HttpTrigger1")
@app.route(route="hello")
def test_function(req: func.HttpRequest) -> func.HttpResponse:
     logging.info('Python HTTP trigger function processed a request.')

     return func.HttpResponse(f"Hello",  status_code=200)