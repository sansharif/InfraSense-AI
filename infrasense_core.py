"""Testable data, assessment and report logic for InfraSense AI."""
import json
import time
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, ValidationError

MODEL = "gemini-3.5-flash-lite"
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 30_000_000


class RoadAssessment(BaseModel):
    defect_type: Literal["pothole", "crack", "no_visible_defect", "unclear"]
    severity: Literal["none", "low", "medium", "high", "unknown"]
    observation: str
    rationale: str
    uncertain: bool
    follow_up: str


PROMPT = """You are a road-surface visual inspection assistant.
Observe only the visible photograph. Identify pothole, crack,
no_visible_defect, or unclear. If a road surface is not clearly visible,
use unclear, unknown severity, and uncertain=true.
If no visible defect is present, use no_visible_defect and severity=none.
If a defect is present, assess provisional low, medium, high, or unknown
severity. If appearance, water, shadows, scale, or image quality make
classification or severity uncertain, set uncertain=true.
Describe visible evidence briefly. Do not infer hidden layers, precise
dimensions, depth, structural capacity, repair costs, or road safety.
Suggest human inspection or follow-up; never claim that a work order
was dispatched. Return only JSON conforming to the requested schema."""


def load_roads(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("type") != "FeatureCollection":
        raise ValueError("Expected a GeoJSON FeatureCollection")
    roads = {}
    for feature in data["features"]:
        props = feature["properties"]
        ident = int(props["OBJECTID"])
        if ident in roads:
            raise ValueError("Duplicate road ID in source data")
        if not feature.get("geometry"):
            continue
        roads[ident] = feature
    if not roads:
        raise ValueError("No valid roads found")
    return roads


def road_name(feature):
    props = feature["properties"]
    return props.get("LABEL") or props.get("FULLNAME") or "Unnamed road"


def road_label(feature):
    p = feature["properties"]
    return (
        f"{road_name(feature)} — ID {p['OBJECTID']} "
        f"({p.get('ROADFROM') or 'unknown'} to {p.get('ROADTO') or 'unknown'})"
    )


def validate_image(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a JPG or PNG image no larger than 10 MB.")
    with Image.open(BytesIO(data)) as source:
        if source.format not in ("JPEG", "PNG"):
            raise ValueError("Only JPG and PNG images are supported.")
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("Image exceeds the 30-megapixel limit.")
        source.load()
        # Orientation is applied, then pixel-only RGB is sent without EXIF.
        transformed = ImageOps.exif_transpose(source).convert("RGB")
        clean = Image.new("RGB", transformed.size)
        clean.paste(transformed)
    return clean


def assign_priority(assessment):
    if assessment.uncertain or assessment.defect_type == "unclear":
        return "Human Review"
    if assessment.defect_type == "no_visible_defect":
        return "Routine" if assessment.severity == "none" else "Human Review"
    return {"high": "High", "medium": "Medium", "low": "Low"}.get(
        assessment.severity, "Human Review"
    )


def assess_image(client, image):
    from google.genai import types

    start = time.perf_counter()
    for attempt in range(2):
        response = client.models.generate_content(
            model=MODEL,
            contents=[PROMPT, image],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=RoadAssessment,
            ),
        )
        try:
            assessment = RoadAssessment.model_validate_json(response.text)
            return assessment, time.perf_counter() - start
        except (ValidationError, TypeError, ValueError):
            if attempt == 1:
                raise RuntimeError("AI returned an invalid report twice. Human review is needed.")


def build_report(assessment, image_bytes, filename, feature, confirmed, latency):
    props = feature["properties"]
    priority = assign_priority(assessment)
    report = {
        "report_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_image": Path(filename).name,
        "model": MODEL,
        "road_objectid": int(props["OBJECTID"]) if confirmed else None,
        "road_name": road_name(feature) if confirmed else None,
        "demo_road_objectid": None if confirmed else int(props["OBJECTID"]),
        "demo_road_name": None if confirmed else road_name(feature),
        "location_status": "self_reported" if confirmed else "demo_unverified",
        "location_verified": False,  # No independent location verification.
        **assessment.model_dump(),
        "priority": priority,
        "review_required": priority != "Routine",
        "image_bytes": len(image_bytes),
        "analysis_seconds": round(latency, 3),
    }
    return report


def compact_bytes(report):
    return json.dumps(
        report, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def payload_metrics(report):
    original = report["image_bytes"]
    compact = len(compact_bytes(report))
    if original <= 0:
        raise ValueError("Original image size must be positive")
    return {
        "original": original,
        "compact": compact,
        "reduction": 100 * (1 - compact / original),
        "ratio": original / compact,
    }
