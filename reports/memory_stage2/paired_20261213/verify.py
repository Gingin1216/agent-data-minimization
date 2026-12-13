"""Verify published paired results locally using only the Python standard library."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).parent


def read_csv(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    tasks = json.loads((ROOT.parent / "MEMORY_STAGE2_TASKS.json").read_text("utf8"))
    keys = {(t["id"], g) for t in tasks for g in ("E1", "E5")}
    cells = read_csv("PAIRED_RESULTS.csv")
    requests = read_csv("REQUEST_AUDIT.csv")
    summary = json.loads((ROOT / "PAIRED_SUMMARY.json").read_text("utf8"))
    manifest = json.loads((ROOT / "manifest.json").read_text("utf8"))
    assert len(keys) == len(cells) == 60 and len(requests) == 92
    records = {(x["task"], x["group"]): x for x in cells}
    assert set(records) == keys
    assert [(x["task"], x["group"]) for x in requests if x["attempt"] == "0"] == [
        (s[0], s[1]) for s in manifest["schedule"]]
    assert sum(int(x["requests"]) for x in cells) == len(requests)
    for key, cell in records.items():
        rows = [x for x in requests if (x["task"], x["group"]) == key]
        assert len(rows) == int(cell["requests"]) == int(cell["repairs"]) + 1
        assert [x["attempt"] for x in rows] in (["0"], ["0", "1"])
        assert len(rows) == 1 or rows[0]["passed"] == "False"
        for col, field, row in (("first","passed",rows[0]), ("final","passed",rows[-1]),
                                ("minimal","minimal",rows[-1]), ("utility","utility",rows[-1])):
            assert int(cell[col]) == (row[field] == "True")
        assert sum(int(x["input_tokens"]) for x in rows) == int(cell["prompt_tokens"])
        assert sum(int(x["output_tokens"]) for x in rows) == int(cell["completion_tokens"])
        assert int(cell["total_tokens"]) == int(cell["prompt_tokens"]) + int(cell["completion_tokens"])
    for scope in ("all","pilot","new",*"ABCDE"):
        subset = [x for x in cells if scope in ("all", x["cohort"], x["task"][0])]
        for group in ("E1", "E5"):
            for col, expected in summary[scope][group].items():
                assert round(sum(float(x[col]) for x in subset if x["group"] == group),3) == expected
        for col in ("first","final"):
            diffs = [int(x[col])-int(records[x["task"],"E1"][col]) for x in subset if x["group"]=="E5"]
            assert [diffs.count(v) for v in (1,0,-1)] == summary[scope][col+"_wtl"]
    print("Verified 30 tasks, 60 cells, 92 requests and 8 summary strata")


if __name__ == "__main__":
    main()
