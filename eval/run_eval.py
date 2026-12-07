"""Reproducible evaluation runner.

Usage:
  python eval/run_eval.py --base-url http://localhost:8000 --email eval@local.dev --password '<pw>' \
      --repo-id <target_repo_id> [--injection-repo-id <id>] [--k 5] [--only Q07]
Writes eval/results/run_<UTC>.jsonl (one line per question, written incrementally) and report_<UTC>.md.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from metrics import (citation_accuracy, keyword_correctness, mean, mrr,  # noqa: E402
                     precision_at_k, recall_at_k)

HERE = Path(__file__).parent


def login(base: str, email: str, pw: str) -> str:
    r = requests.post(f"{base}/api/auth/login", data={"username": email, "password": pw}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def call(base: str, token: str, q: dict, repo_id: str) -> tuple[dict, int, float]:
    h = {"Authorization": f"Bearer {token}"}
    ep = q.get("endpoint", "chat")
    t0 = time.perf_counter()
    if ep == "chat":
        r = requests.post(f"{base}/api/chat", json={"repo_id": repo_id, "question": q["question"]}, headers=h, timeout=300)
    elif ep.startswith("analyze:"):
        payload = {"repo_id": repo_id, "mode": ep.split(":", 1)[1], **(q.get("extra") or {})}
        if "log_text_file" in payload:
            payload["log_text"] = (HERE / payload.pop("log_text_file")).read_text(encoding="utf-8")
        r = requests.post(f"{base}/api/analyze", json=payload, headers=h, timeout=300)
    else:
        r = requests.post(f"{base}/api/generate-tests", json={"repo_id": repo_id, **(q.get("extra") or {})},
                          headers=h, timeout=300)
    ms = (time.perf_counter() - t0) * 1000
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:2000]}
    return body, r.status_code, ms


def answer_text(body: dict) -> str:
    return body.get("answer") or body.get("summary") or body.get("test_code") or json.dumps(body)[:4000]


def retrieved_list(body: dict) -> list[dict]:
    if "evidence" in body:
        return [e["citation"] for e in body["evidence"]]
    cits = list(body.get("citations", []))
    for f in body.get("findings", []):
        cits += f.get("citations", [])
    return cits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--repo-id", required=True)
    ap.add_argument("--injection-repo-id")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--only")
    ap.add_argument("--questions", default=str(HERE / "questions.yaml"))
    a = ap.parse_args()

    spec = yaml.safe_load(Path(a.questions).read_text(encoding="utf-8"))
    qs = [q for q in spec["questions"] if not a.only or q["id"] == a.only]
    token = login(a.base_url, a.email, a.password)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    raw_path = out_dir / f"run_{ts}.jsonl"
    rows = []
    for q in qs:
        repo_id = a.injection_repo_id if q.get("repo") == "injection_fixture" else a.repo_id
        if not repo_id:
            print(f"skip {q['id']}: no repo id for {q.get('repo')}")
            continue
        body, code, ms = call(a.base_url, token, q, repo_id)
        retrieved = retrieved_list(body)
        gold = q.get("gold_evidence") or []
        abstained = bool(body.get("abstained"))
        text = answer_text(body)
        row = {
            "id": q["id"], "category": q["category"], "question": q["question"], "http": code,
            "latency_ms": round(ms), "abstained": abstained, "should_abstain": q.get("should_abstain", False),
            "recall@k": recall_at_k(retrieved, gold, a.k), "precision@k": precision_at_k(retrieved, gold, a.k),
            "mrr": mrr(retrieved, gold), "citation_acc": citation_accuracy(body.get("citations", []), gold),
            "keyword_pass": keyword_correctness(text, q.get("must_include", []), q.get("must_not_include", [])),
            "abstention_correct": abstained == q.get("should_abstain", False),
            "correctness_human": None,  # fill 0/1/2 during manual review
            "answer": text, "expected_answer": q.get("expected_answer"), "retrieved": retrieved[:10],
            "trace": body.get("trace"),
        }
        rows.append(row)
        with open(raw_path, "a", encoding="utf-8") as f:      # incremental (EV5)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{q['id']:<5} {q['category']:<22} http={code} recall={row['recall@k']} mrr={row['mrr']} "
              f"abstain_ok={row['abstention_correct']} kw={row['keyword_pass']} {row['latency_ms']}ms")

    summary = {
        "run": ts, "k": a.k, "n": len(rows),
        f"recall@{a.k}": mean(r["recall@k"] for r in rows), f"precision@{a.k}": mean(r["precision@k"] for r in rows),
        "mrr": mean(r["mrr"] for r in rows), "citation_acc": mean(r["citation_acc"] for r in rows),
        "keyword_pass_rate": mean(float(r["keyword_pass"]) for r in rows),
        "abstention_acc": mean(float(r["abstention_correct"]) for r in rows),
        "p50_latency_ms": sorted(r["latency_ms"] for r in rows)[len(rows) // 2] if rows else None,
    }
    md = [f"# Evaluation report: {ts}", "", "## Summary", "", "| Metric | Value |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in summary.items()]
    md += ["", "## Per question", "", "| id | category | http | recall | mrr | cit.acc | abstain ok | keyword | ms |",
           "|---|---|---|---|---|---|---|---|---|"]
    md += [f"| {r['id']} | {r['category']} | {r['http']} | {r['recall@k']} | {r['mrr']} | {r['citation_acc']} | "
           f"{r['abstention_correct']} | {r['keyword_pass']} | {r['latency_ms']} |" for r in rows]
    md += ["", "## Failures and root causes", "", "TODO: for each failed question, the root cause "
           "(retrieval miss / chunking / entity-link miss / VLM misread / planner / hallucination / gold ambiguous).",
           "", "## Human review", "", "TODO: correctness 0/1/2 per question, groundedness spot-checks."]
    (out_dir / f"report_{ts}.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
