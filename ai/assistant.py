from typing import Literal
from pydantic import BaseModel, ValidationError
from integrations.ollama_client import ask_qwen

from ai.prompts import create_health_prompt

from analytics.temperature import analyse_temperature
from analytics.fan import analyse_fan


ACTIONS = {
    "check_uploads": "Compare upload gaps with router and Raspberry Pi restart logs.",
    "check_cooling": "Compare fan state with CPU readings around temperature peaks.",
    "measure_load": "Record CPU utilization to separate workload and outdoor temperature effects.",
    "monitor": "Continue tracking temperatures and fan operation over several days.",
}


class HealthReport(BaseModel):
    recommendation: Literal["check_uploads", "check_cooling", "measure_load", "monitor"]


def analyse_system(telemetry, history=None):

    temperature_analysis = analyse_temperature(
        telemetry["cpu_temperature"]
    )

    fan_analysis = analyse_fan(
        telemetry["fan_status"]
    )

    prompt = create_health_prompt(
        telemetry,
        temperature_analysis,
        fan_analysis,
        history
    )

    reply = ask_qwen(prompt, schema=HealthReport.model_json_schema())
    try:
        parsed = HealthReport.model_validate_json(reply)
        report = "Recommended next check: " + ACTIONS[parsed.recommendation]
    except ValidationError:
        report = ""

    return {
        "temperature": temperature_analysis,
        "fan": fan_analysis,
        "ai_report": report
    }