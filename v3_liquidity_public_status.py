"""Prepare the public score/CSV extension without exposing private inputs.

Pending means unknown, not zero. Only a future independently authorized
publication step may replace the baseline ranking. This adapter never accepts
a research comparison as production data and never touches existing CSV/JSON.
"""
import csv
from io import StringIO
from hashlib import sha256
import json
from datetime import date
from pathlib import Path

SCHEMA = "v33-liquidity-public-status-1"
BASELINE = "v3-stable-r1e-operational-research"
JSON_FILE = "v3-liquidity-public-status.json"
CSV_FILE = "v3-liquidity-public-status.csv"


def build(report, catalog):
    day = report["asof"]
    if (date.fromisoformat(day).isoformat() != day or catalog["date"] != day
            or report["version"] != BASELINE):
        raise ValueError("unaligned_public_score_source")
    members = {r["code"]: r for r in catalog["rows"]}
    if len(members) != len(catalog["rows"]) or set(members) != set(report["rows"]):
        raise ValueError("unaligned_public_roster")
    rows = {}
    for code, r in report["rows"].items():
        member = members[code]
        if any(r[k] != member[k] for k in ("name","market")):
            raise ValueError("unaligned_public_identity")
        rows[code] = {"name":r["name"],"market":r["market"],"baseline_rank":r["rank"],
            "baseline_score":r["score"],"available":r["available"],
            "liquidity_points":None,"liquidity_status":"pending_verification",
            "adjusted_rank":None,"adjusted_score":None}
    return {"schema":SCHEMA,"asof":day,"baseline_version":BASELINE,
        "baseline_sha256":sha256(json.dumps(report,sort_keys=True,separators=(",",":"),
            ensure_ascii=False,allow_nan=False).encode()).hexdigest(),
        "production_applied":False,"source_verified":False,"listed_count":len(rows),
        "rows":rows}


def as_csv(payload):
    out=StringIO(newline="")
    out.write("\ufeff")
    writer=csv.writer(out)
    writer.writerow(["기준일","종목코드","종목명","시장","기존순위","기존점수","확보배점",
                     "거래대금가감점","가감점상태","적용후순위","적용후점수"])
    def safe(v):
        return "'"+v if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r")) else v
    for code,r in sorted(payload["rows"].items(),
            key=lambda x:(x[1]["baseline_rank"] is None,x[1]["baseline_rank"] or 0,x[0])):
        writer.writerow([payload["asof"],code,safe(r["name"]),r["market"],
            r["baseline_rank"],r["baseline_score"],r["available"],None,"원천 검증 대기",None,None])
    return out.getvalue()


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--docs",type=Path,default=Path("docs"))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.output.resolve()==a.docs.resolve():
        raise ValueError("preview_output_must_be_separate")
    def read(name):
        return json.loads((a.docs/name).read_bytes())
    payload=build(read("v3-operational-research-scores.json"),read("v22-market-catalog.json"))
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/JSON_FILE).write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    (a.output/CSV_FILE).write_bytes(as_csv(payload).encode("utf-8"))
    print(json.dumps({"asof":payload["asof"],"listed_count":payload["listed_count"],
                      "production_applied":False}))


if __name__=="__main__":
    main()
