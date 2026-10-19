"""Use the existing reviewed Groq rubric for the isolated v4 tuning trial."""

import argparse
import json
import runpy
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).resolve().parent


def assess() -> dict[str, Any]:
    original = runpy.run_path(str(FOLDER.parent / "groq-tuning/score.py"))
    return original["assess"](FOLDER, expected_version="groq-evidence-draft-v4")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    result = assess()
    path = FOLDER / "measurement.json"
    if args.write:
        with path.open("x") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    else:
        assert json.loads(path.read_text()) == result
    print(
        "Groq v4 tuning:", "PASS" if result["meets_local_replacement_check"] else "FAIL"
    )
    if args.gate and not result["meets_local_replacement_check"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
