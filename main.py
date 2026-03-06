import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
import json

from apify_client import ApifyClient
from dotenv import load_dotenv
from supabase import Client, create_client


def log(message: str) -> None:
    """Print a timestamped log line."""
    timestamp = datetime.now().isoformat(timespec="seconds")
    print(f"[{timestamp}] {message}", flush=True)

# region agent log
DEBUG_LOG_PATH = "debug-d1b9bc.log"
DEBUG_SESSION_ID = "d1b9bc"


def debug_log(hypothesis_id: str, location: str, message: str, data: Dict[str, Any]) -> None:
    """Append one NDJSON debug line (avoid secrets/PII)."""
    payload = {
        "sessionId": DEBUG_SESSION_ID,
        "runId": "pre-fix",
        "hypothesisId": hypothesis_id,
        "location": location,
        "message": message,
        "data": data,
        "timestamp": int(time.time() * 1000),
    }
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        # Never let debug logging break the pipeline.
        pass
# endregion agent log


def load_config() -> Dict[str, str]:
    """Load configuration from environment variables."""
    load_dotenv()

    apify_token = os.getenv("APIFY_API_TOKEN")
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_KEY")

    missing = [
        name
        for name, value in [
            ("APIFY_API_TOKEN", apify_token),
            ("SUPABASE_URL", supabase_url),
            ("SUPABASE_KEY", supabase_key),
        ]
        if not value
    ]
    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}"
        )

    return {
        "APIFY_API_TOKEN": apify_token,  # type: ignore[return-value]
        "SUPABASE_URL": supabase_url,    # type: ignore[return-value]
        "SUPABASE_KEY": supabase_key,    # type: ignore[return-value]
    }


def create_supabase_client(url: str, key: str) -> Client:
    """Create and return a Supabase client."""
    return create_client(url, key)


def create_apify_client(token: str) -> ApifyClient:
    """Create and return an Apify client."""
    return ApifyClient(token)


def fetch_apify_jobs(apify_client: ApifyClient) -> List[Dict[str, Any]]:
    """
    Trigger the Apify actor and return the raw JSON items from its dataset.

    Uses the "techupservices/naukri-job-scraper" actor.
    """
    log("Scraping started (triggering Apify actor)...")

    # If you need custom input for the actor, add it here.
    # For now, run with default input and a 2-minute timeout.
    run = apify_client.actor("techupservices/naukri-job-scraper").call(
        run_input={},
        timeout_secs=120,
    )

    dataset_id = run.get("defaultDatasetId")
    if not dataset_id:
        raise RuntimeError("Apify run did not return a defaultDatasetId")

    dataset_client = apify_client.dataset(dataset_id)

    # iterate_items() is a generator; convert to list for easier processing
    items: List[Dict[str, Any]] = list(dataset_client.iterate_items())
    log(f"Scraping finished, fetched {len(items)} raw items from Apify.")
    return items


def save_raw_json(raw_items: List[Dict[str, Any]]) -> None:
    """Save the full raw JSON to a timestamped file and log a small preview."""
    if not raw_items:
        log("No raw items to save to JSON file.")
        return

    os.makedirs("data", exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = os.path.join("data", f"naukri_raw_{timestamp}.json")

    try:
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(raw_items, f, ensure_ascii=False, indent=2)
        log(f"Saved raw JSON with {len(raw_items)} items to {file_path}")

        # Log a short preview of the first item so you can see structure in the terminal.
        try:
            preview = json.dumps(raw_items[0], ensure_ascii=False)[:800]
            log(f"First item preview: {preview}")
        except Exception:
            # If preview fails for any reason, don't break the pipeline.
            pass
    except Exception as exc:
        log(f"Failed to save raw JSON to file: {exc}")


def coerce_to_str(value: Optional[Any]) -> Optional[str]:
    """Convert a value to string if not None/empty, otherwise return None."""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return str(value)


def normalize_skills(value: Any) -> Optional[str]:
    """
    Normalize skills into a comma-separated string.

    Accepts list/tuple/set, or string; otherwise returns None.
    """
    if value is None:
        return None

    # If already a list-like, join items
    if isinstance(value, (list, tuple, set)):
        skills = [str(v).strip() for v in value if str(v).strip()]
        return ", ".join(skills) if skills else None

    # If it's a non-empty string, return as-is
    if isinstance(value, str) and value.strip():
        return value.strip()

    return None


def map_job_record(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Map a single Apify job record to the Supabase `raw_jobs` schema.

    Target schema:
      - job_id
      - job_title
      - company_name
      - location_city
      - experience_required
      - skills_list (comma-separated string)
      - job_description
    """
    # Try multiple likely key variants for each field to improve robustness
    job_id_candidates = {
        "job_id": raw.get("job_id"),
        "jobId": raw.get("jobId"),
        "id": raw.get("id"),
        "jobUrl": raw.get("jobUrl"),
        "job_url": raw.get("job_url"),
        "url": raw.get("url"),
        "link": raw.get("link"),
    }
    job_id = (
        job_id_candidates["job_id"]
        or job_id_candidates["jobId"]
        or job_id_candidates["id"]
        or job_id_candidates["jobUrl"]
        or job_id_candidates["job_url"]
        or job_id_candidates["url"]
        or job_id_candidates["link"]
    )

    job_title = (
        raw.get("job_title")
        or raw.get("jobTitle")
        or raw.get("title")
    )

    company_name = (
        raw.get("company_name")
        or raw.get("companyName")
        or raw.get("company")
    )

    # Location might be a dict, list, or plain string
    location_city = (
        raw.get("location_city")
        or raw.get("locationCity")
        or raw.get("location")
        or raw.get("city")
    )
    if isinstance(location_city, dict):
        # e.g., {"city": "Bangalore", "state": "KA"}
        location_city = (
            location_city.get("city")
            or location_city.get("name")
            or str(location_city)
        )

    experience_required = (
        raw.get("experience_required")
        or raw.get("experienceRequired")
        or raw.get("experience")
    )

    skills_raw = (
        raw.get("skills_list")
        or raw.get("skills")
        or raw.get("skillsList")
        or raw.get("keySkills")
    )

    job_description = (
        raw.get("job_description")
        or raw.get("jobDescription")
        or raw.get("description")
        or raw.get("jobDesc")
    )

    mapped = {
        "job_id": coerce_to_str(job_id),
        "job_title": coerce_to_str(job_title),
        "company_name": coerce_to_str(company_name),
        "location_city": coerce_to_str(location_city),
        "experience_required": coerce_to_str(experience_required),
        "skills_list": normalize_skills(skills_raw),
        "job_description": coerce_to_str(job_description),
    }

    # job_id is the upsert key; drop records without it
    if not mapped["job_id"]:
        # region agent log
        # H1: Actor uses different ID field name than we expect.
        # H2: ID exists but is nested (e.g., raw["job"]["id"]) or non-string type.
        # H3: Some dataset items are non-job records (ads/metadata) lacking IDs.
        debug_log(
            "H1",
            "main.py:map_job_record:missing_job_id",
            "Missing job_id after candidate scan",
            {
                "keys": sorted(list(raw.keys()))[:80],
                "num_keys": len(raw.keys()),
                "id_candidate_types": {
                    k: (type(v).__name__ if v is not None else None)
                    for k, v in job_id_candidates.items()
                },
                "id_candidate_nonempty": {
                    k: (str(v)[:60] if v is not None else None)
                    for k, v in job_id_candidates.items()
                },
                "title_preview": (str(raw.get("title") or raw.get("jobTitle") or raw.get("job_title") or "")[:80]),
            },
        )
        # endregion agent log
        raise ValueError("Job record missing required 'job_id' field")

    return mapped


def map_jobs_for_supabase(raw_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map a list of Apify job records to the Supabase `raw_jobs` schema."""
    mapped: List[Dict[str, Any]] = []

    for raw in raw_items:
        try:
            record = map_job_record(raw)
            mapped.append(record)
        except Exception as exc:
            # Skip records that can't be mapped; log and continue
            log(f"Skipping record due to mapping error: {exc}")

    log(f"Mapped {len(mapped)} items for Supabase insertion.")
    return mapped


def upsert_jobs_to_supabase(
    supabase: Client, jobs: List[Dict[str, Any]]
) -> int:
    """
    Upsert mapped job records into the `raw_jobs` table.

    Uses `job_id` as the conflict target.
    Returns the number of rows Supabase reports.
    """
    if not jobs:
        log("No jobs to upsert to Supabase.")
        return 0

    response = (
        supabase
        .table("raw_jobs")
        .upsert(jobs, on_conflict="job_id")
        .execute()
    )

    # `response.data` should contain the affected rows
    rows = response.data or []
    count = len(rows)
    log(f"Upserted {count} rows into Supabase.")
    return count


def run_pipeline(apify_client: ApifyClient, supabase: Client) -> None:
    """Single full run: scrape from Apify and upsert into Supabase."""
    try:
        log("Pipeline run started.")
        raw_items = fetch_apify_jobs(apify_client)
        save_raw_json(raw_items)
        mapped_jobs = map_jobs_for_supabase(raw_items)
        upsert_jobs_to_supabase(supabase, mapped_jobs)
        log("Pipeline run completed.")
    except Exception as exc:
        # Log any errors but do not crash the scheduler loop
        log(f"Pipeline run failed: {exc}")


def main() -> None:
    config = load_config()

    apify_client = create_apify_client(config["APIFY_API_TOKEN"])
    supabase_client = create_supabase_client(
        config["SUPABASE_URL"],
        config["SUPABASE_KEY"],
    )

    # Continuous loop: run scraper (up to 2 minutes) then sleep 10 seconds.
    while True:
        run_pipeline(apify_client, supabase_client)
        log("Sleeping for 10 seconds before next run...")
        time.sleep(10)


if __name__ == "__main__":
    main()
