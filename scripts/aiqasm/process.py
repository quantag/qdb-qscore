import os
import uuid
import base64
import json
import logging
from pathlib import Path
from datetime import datetime
import requests

from app_config import model_limits, max_tokens

API_BASE_URL = "https://cryspprod3.quantag-it.com:444/api12"
HEADERS = {"Content-Type": "application/json"}
TIMEOUT = 30  # seconds

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

def create_temp_dir() -> Path:
    job_id = datetime.now().strftime("job_%Y%m%d_%H%M%S") + "_" + str(uuid.uuid4())[:8]
    path = Path("/tmp/aiqasm") / job_id
    (path / "chunks").mkdir(parents=True, exist_ok=True)
    (path / "optimized").mkdir(exist_ok=True)
    return path

def save_b64(path: Path, content: str):
    with open(path, "w") as f:
        f.write(content)

def post_json(endpoint: str, payload: dict) -> dict:
    url = f"{API_BASE_URL}/{endpoint}"
    response = requests.post(url, headers=HEADERS, json=payload, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def process_qasm(decoded_qasm: str, model: str = "gpt-4o", validate: bool = False) -> dict:
    if model not in model_limits:
        raise ValueError(f"Unknown model: {model}")
    
    temp_dir = create_temp_dir()
    (temp_dir / "input.qasm").write_text(decoded_qasm)
    qasm_b64 = base64.b64encode(decoded_qasm.encode()).decode()
    # Estimate token count
    token_req = {
        "qasm_b64": qasm_b64,
        "model": model
    }
    logger.info(f"[TOKENS] Request payload: {json.dumps(token_req)}")
    token_resp = post_json("tokens", token_req)
    #input_tokens = token_resp.get("tokens", {}).get("input", 0)
    input_tokens = token_resp.get("tokens", 0)

    max_model_tokens = model_limits[model]
    logger.info(f"Estimated tokens: {input_tokens} max_model_tokens: {max_model_tokens} model: {model}")

    if input_tokens < max_model_tokens - max_tokens:
        # Direct optimization
        logger.info("Calling /optimize directly...")
        opt_resp = post_json("optimize", {
            "qasm": qasm_b64,
            "model": model
        })
        save_b64(temp_dir / "optimized.qasm.b64", opt_resp["qasm"])

        if validate:
            # Validate optimized output
            validate_req = {"qasm_b64": opt_resp["qasm"]}
            try:
                validate_resp = post_json("validate", validate_req)
                if not validate_resp.get("valid", False):
                    logger.error(f"Validation failed: {validate_resp.get('error')}")
                    return {"error": f"Validation failed: {validate_resp.get('error')}"}
                else:
                    logger.info("Optimized QASM validated successfully.")
            except Exception as e:
                logger.error("Error during validation of optimized QASM")
                return {"error": f"Exception during validation: {str(e)}"}

        return {
            "mode": "single",
            "temp_dir": str(temp_dir),
            "optimized_qasm_b64": opt_resp["qasm"]
        }
    else:
        # Split  Optimize Join
        logger.info("Splitting input QASM...")
        split_resp = post_json("split", {
            "qasm": qasm_b64,
            "model": model
        })

        chunk_b64_list = split_resp["chunks"]
        opt_chunk_b64s = []

        for i, chunk_b64 in enumerate(chunk_b64_list):
            save_b64(temp_dir / f"chunks/chunk_{i}.qasm.b64", chunk_b64)
            chunk_tokens = token_info.get("tokens", -1)
            logger.info(f"Optimizing chunk {i}... [size: {chunk_tokens} tokens]")
#            logger.info(f"Optimizing chunk {i}...")
            opt_resp = post_json("optimize", {
                "qasm_b64": chunk_b64,
                "model": model
            })
            opt_chunk_b64 = opt_resp["optimized_qasm_b64"]

            if validate:
                # Validate optimized chunk before proceeding
                validate_req = {"qasm_b64": opt_chunk_b64}
                try:
                    validate_resp = post_json("validate", validate_req)
                    if not validate_resp.get("valid", False):
                        logger.error(f"Validation failed for chunk {i}: {validate_resp.get('error')}")
                        return {"error": f"Validation failed for chunk {i}: {validate_resp.get('error')}"}
                    else:
                        logger.info(f"Chunk {i} validated successfully.")
                except Exception as e:
                        logger.error(f"Error validating chunk {i}")
                        return {"error": f"Exception during validation of chunk {i}: {str(e)}"}

            opt_chunk_b64s.append(opt_chunk_b64)
            save_b64(temp_dir / f"optimized/opt_{i}.qasm.b64", opt_chunk_b64)

        logger.info("Joining optimized chunks...")
        join_resp = post_json("join", {
            "chunks": opt_chunk_b64s
        })

        final_b64 = join_resp["joined_qasm_b64"]
        save_b64(temp_dir / "joined.qasm.b64", final_b64)

        return {
            "mode": "chunked",
            "temp_dir": str(temp_dir),
            "optimized_qasm_b64": final_b64
        }
