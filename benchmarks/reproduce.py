"""Re-run the published, model-free protocol and check the recorded score hashes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def run(output, name, *args):
    with (output / (name+".json")).open("x", encoding="utf-8") as file:
        subprocess.run([sys.executable, *args], cwd=HERE, stdout=file, check=True)
    return json.loads((output / (name+".json")).read_text(encoding="utf-8"))


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--datasets", type=Path)
    args = parser.parse_args()
    output = args.out.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    reference = json.loads((HERE/"reference-v1.json").read_text(encoding="utf-8"))
    for index in (1, 2):
        report = run(output, f"paired-{index}", "suite.py", "--seeds", "3")
        for key in ("fixture_hash", "result_hash", "source_hashes"):
            require(report[key] == reference["paired"][key], f"paired run {index} changed {key}")
    for mode in ("disabled", "native_shared", "native_project", "secure"):
        run(output, "resources-"+mode, "suite.py", "--condition", mode)
    echo = run(output, "echo", "memory.py", "echo", "--queries", "20")
    baseline = json.loads((HERE/"echo-source-v1.json").read_text(encoding="utf-8"))
    for phase in ("baseline","pending","approved"):
        for key in ("source_recall_at_1","source_recall_at_5","source_recall_at_10","mrr_at_10","summary_share_at_10"):
            require(echo[phase][key] == baseline[phase][key], f"echo changed {phase} {key}")
    core = run(output, "core", "core.py", "--records","100","--queries","50")
    require(core["recall_at_1"] == 1, "Literal retrieval changed")
    run(output, "delivery", "result_delivery.py", "--tasks","30")
    run(output, "recovery", "recovery.py", "--records","100")
    print("Matched paired and echo baselines. Core, delivery and recovery completed.")
    if not args.datasets:
        print("External datasets skipped. No model or live agent was used.")
        return
    for kind, file in (("locomo","locomo10.json"), ("longmemeval","longmemeval_s_cleaned.json")):
        expected = reference[kind]
        measured = run(output, kind, "external.py", kind, str(args.datasets.resolve()/file),
                       "--sha256", expected["sha256"])
        require(measured["result_hash"] == expected["result_hash"], f"{kind} scores changed")
        print(kind, "matched", measured["n"], "queries")


if __name__ == "__main__":
    main()
