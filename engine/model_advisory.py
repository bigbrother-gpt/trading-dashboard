"""Experimental, offline llama.cpp triage. The model cannot emit facts, prices or causes."""
import argparse
import json
import subprocess
from pathlib import Path

MODEL = "Qwen2.5-0.5B-Instruct-GGUF (Q4_K_M)"
OPTIONS = ("check_overlapping_release", "check_session_liquidity", "check_instrument_definition", "abstain")
GRAMMAR = "root ::= " + " | ".join('"' + option + '"' for option in OPTIONS)


def advisory(event, runtime, model, execute=subprocess.run):
    review = event.get("divergence_review") or []
    if not review:
        return {"status": "not_applicable", "model": MODEL, "triage": None}
    # All text passed to the model below is static; only the number of divergences comes from data.
    prompt = ("An economic release had documented directional divergences. "
              f"Count: {min(len(review), 7)}. "
              "Suggest a single first evidence check, never a cause or a buy/sell signal. "
              "Check overlapping releases, session liquidity or instrument definition; otherwise abstain. "
              "Output code: ")
    argv = [str(Path(runtime).resolve()), "-m", str(Path(model).resolve()), "--offline",
            "--no-conversation", "--no-display-prompt", "--simple-io", "--grammar", GRAMMAR,
            "-t", "2", "-c", "512", "-n", "32", "--temp", "0", "-p", prompt]
    try:
        run = execute(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=True)
        answer = run.stdout.strip().removesuffix(" [end of text]").strip()
        if answer not in OPTIONS:
            raise ValueError("Nonconforming model output")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"status": "unavailable", "model": MODEL, "triage": None}
    return {"status": "experimental_advisory", "model": MODEL, "triage": answer,
            "note": "Evidence-check suggestion only, not a financial conclusion or explanation."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    events = json.loads(args.input.read_text(encoding="utf-8"))["events"]
    result = {"events": [{"event_id": event["event_id"], **advisory(event, args.runtime, args.model)}
                         for event in events[:10]]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + ".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)


if __name__ == "__main__":
    main()
