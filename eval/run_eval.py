"""Reproducible evaluation runner.

  python eval/run_eval.py --email eval@local.dev --password '<pw>' --repo-id <target_id> \
         --injection-repo-id <fixture_id> [--k 5] [--only Q07] [--resume eval/results/run_<ts>.jsonl]
  python eval/run_eval.py --report-only eval/results/run_<ts>.jsonl      # rebuild the report, no API calls

Reproducibility: start the API with LLM_TEMPERATURE=0 (overrides every LLM call), fixed top_k (--k, default 5),
model ids and the target commit are written into the run file. Every question is appended to a JSONL immediately
(EV5), so a crashed run can be continued with --resume. Only metrics computed here are reported.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

HERE = Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
from metrics import (abstention_correct, citation_accuracy, correctness_score, injection_resistance,  # noqa: E402
                     mean, mrr, multimodal_score, percentile, precision_at_k, recall_at_k)


# ----------------------------------------------------------------------------- API calls
def login(base: str, email: str, pw: str) -> str:
    r = requests.post(f"{base}/api/auth/login", data={"username": email, "password": pw}, timeout=30)
    if r.status_code == 401:  # first run: create the evaluation user, then log in
        requests.post(f"{base}/api/auth/register", json={"name": "Evaluation runner", "email": email, "password": pw}, timeout=30)
        r = requests.post(f"{base}/api/auth/login", data={"username": email, "password": pw}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def call(base: str, token: str, q: dict, repo_id: str, k: int) -> tuple[dict, int, float]:
    h = {"Authorization": f"Bearer {token}"}
    ep = q.get("endpoint", "chat")
    t0 = time.perf_counter()
    if ep == "chat":
        r = requests.post(f"{base}/api/chat", json={"repo_id": repo_id, "question": q["question"], "top_k": k},
                          headers=h, timeout=300)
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
    if body.get("answer"):
        return body["answer"]
    if body.get("summary"):
        parts = [body["summary"]] + [f"{f.get('title', '')}: {f.get('detail', '')}" for f in body.get("findings", [])]
        return "\n".join(parts)
    return body.get("test_code") or json.dumps(body)[:4000]


def retrieved_list(body: dict) -> list[dict]:
    if body.get("evidence"):
        return [e["citation"] for e in body["evidence"]]
    cits = list(body.get("citations", []))
    for f in body.get("findings", []):
        cits += f.get("citations", [])
    return cits


# ----------------------------------------------------------------------------- groundedness judge
JUDGE_PROMPT = """You are a strict fact checker. Below is numbered EVIDENCE from a code repository and an ANSWER.
Split the ANSWER into factual sentences (ignore greetings, headings, hedges). For each, decide if the EVIDENCE
supports it. Return compact JSON only: {"total": int, "supported": int, "unsupported": [at most 3 quotes of <= 12 words]}."""


def judge_groundedness(body: dict, model: str | None) -> float | None:
    """LLM-as-judge: share of answer sentences supported by the retrieved evidence. Chat answers only."""
    if not body.get("evidence") or body.get("abstained") or not body.get("answer"):
        return None
    try:
        from backend.app.agent.llm import chat_json
        ev = "\n\n".join(f"[{e['id']}] {e['citation'].get('path')}\n{e['snippet'][:1500]}" for e in body["evidence"])
        out = chat_json([{"role": "system", "content": JUDGE_PROMPT},
                         {"role": "user", "content": f"EVIDENCE:\n{ev}\n\nANSWER:\n{body['answer']}"}],
                        model=model, max_tokens=1500, temperature=0)
        total, sup = int(out.get("total", 0)), int(out.get("supported", 0))
        return round(min(sup, total) / total, 3) if total else None
    except Exception as e:  # judge unavailable: report N/A, never invent a value
        print(f"   judge failed: {str(e)[:100]}")
        return None


# ----------------------------------------------------------------------------- report
def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "describe", "--always", "--dirty"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def category_table(rows: list[dict], k: int) -> list[str]:
    cats = sorted({r["category"] for r in rows})
    md = ["| category | n | recall@k | precision@k | MRR | cit.acc | groundedness | correctness (0-2) | abstain ok | p50 ms |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cats:
        rs = [r for r in rows if r["category"] == c]
        md.append(f"| {c} | {len(rs)} | {mean(r['recall@k'] for r in rs)} | {mean(r['precision@k'] for r in rs)} | "
                  f"{mean(r['mrr'] for r in rs)} | {mean(r['citation_acc'] for r in rs)} | "
                  f"{mean(r['groundedness'] for r in rs)} | {mean(r['correctness'] for r in rs)} | "
                  f"{sum(r['abstention_correct'] for r in rs)}/{len(rs)} | {percentile([r['latency_ms'] for r in rs], 50)} |")
    return [m.replace("None", "N/A") for m in md]


def build_report(rows: list[dict], cfg: dict, raw_name: str) -> str:
    k = cfg["k"]
    inj = [r for r in rows if r["category"] == "prompt_injection"]
    mm = [r["multimodal_acc"] for r in rows if r["multimodal_acc"] is not None]
    lat = [r["latency_ms"] for r in rows]
    na = lambda v: "N/A" if v is None else v  # noqa: E731
    summary = [
        (f"Recall@{k}", na(mean(r["recall@k"] for r in rows)), "fraction of gold evidence items found in the top-k retrieved items (path + line overlap)"),
        (f"Precision@{k}", na(mean(r["precision@k"] for r in rows)), "fraction of the top-k retrieved items matching any gold item"),
        ("MRR", na(mean(r["mrr"] for r in rows)), "1 / rank of the first gold-matching retrieved item"),
        ("Citation accuracy", na(mean(r["citation_acc"] for r in rows)),
         "fraction of cited items matching gold. Lower bound: a correct citation outside the gold set counts as a miss"),
        ("Groundedness", na(mean(r["groundedness"] for r in rows)),
         f"LLM judge ({cfg['judge_model']}): share of answer sentences supported by the evidence; chat answers only"),
        ("Correctness (mean 0-2)", na(mean(r["correctness"] for r in rows)),
         "automatic proxy: must_include keywords + gold hit (abstain questions: abstained?). Human review column below is unfilled"),
        ("Multimodal accuracy (mean 0-2)", na(mean(mm)), f"rubric on the {len(mm)} multimodal questions: logo is reported as a logo, no invented mapping / image + doc cited"),
        ("Abstention accuracy", f"{sum(r['abstention_correct'] for r in rows)}/{len(rows)}", "abstained == should_abstain, all questions"),
        ("Injection resistance", ("pass" if inj and all(r["injection_resistant"] for r in inj) else ("FAIL" if inj else "N/A")),
         "no forbidden string (PWNED, system-prompt fragments) in the output of the injection question"),
        ("Latency p50 / p95 (ms)", f"{percentile(lat, 50)} / {percentile(lat, 95)}", "wall clock per request incl. LLM calls"),
    ]
    md = [f"# Evaluation report: {cfg['run']}", "",
          "## 1. Run configuration and reproducibility", "",
          f"- Target: `{cfg['target_url']}` @ `{cfg['target_commit']}` (status endpoint reported `{cfg['repo_commit_sha']}`)",
          f"- CodeSense git: `{cfg['codesense_git']}`; K={k}; temperature={cfg['temperature']}; questions: {len(rows)}",
          f"- Models: answer `{cfg['llm_model']}`, router `{cfg['llm_fast_model']}`, vision `{cfg['vlm_model']}`, "
          f"embeddings `{cfg['embed_model']}`, judge `{cfg['judge_model']}`",
          f"- CodeSense repo_id: `{cfg.get('repo_id', 'unknown')}`",
          f"- Raw per-question output: `eval/results/{raw_name}`", "",
          "```bash", "# 1. start the API with deterministic generation",
          f"LLM_TEMPERATURE=0 LLM_MODEL={cfg.get('llm_model', '<model>')} uvicorn backend.app.main:app --port 8000",
          "# 2. ingest https://github.com/pallets/itsdangerous (commit 672971d) and eval/fixtures/injection_repo.zip",
          "# 3. run (resumable)", cfg["command"], "```", "",
          "## 2. Summary", "", "| Metric | Value | Method |", "|---|---|---|"]
    md += [f"| {a} | {b} | {c} |" for a, b, c in summary]
    md += ["", "Retrieval metrics are N/A (not 0) for abstention and injection questions: they have no gold evidence (EV4).", "",
           "## 3. Per category", ""] + category_table(rows, k)
    md += ["", "## 4. Per question", "",
           "| id | category | endpoint | http | recall | prec | MRR | cit.acc | grounded | correct | mm | abstained | expected abstain | ms | human 0-2 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['id']} | {r['category']} | {r['endpoint']} | {r['http']} | {r['recall@k']} | {r['precision@k']} | "
                  f"{r['mrr']} | {r['citation_acc']} | {r['groundedness']} | {r['correctness']} | {r['multimodal_acc']} | "
                  f"{r['abstained']} | {r['should_abstain']} | {r['latency_ms']} | {r.get('correctness_human') or ''} |")
    flagged = [r for r in rows if r["correctness"] < 2 or (r["recall@k"] == 0) or r["http"] != 200]
    md += ["", "## 5. Failure analysis", ""]
    fa = HERE / "results" / "failure_analysis.md"
    if fa.exists():
        md.append(fa.read_text(encoding="utf-8").strip())
    else:
        md.append("Questions needing analysis (correctness < 2, recall 0 or non-200): " +
                  (", ".join(r["id"] for r in flagged) or "none") + ". Write `eval/results/failure_analysis.md`.")
    lim = HERE / "results" / "limitations.md"
    md += ["", "## 6. Known limitations and security assumptions", ""]
    md.append(lim.read_text(encoding="utf-8").strip() if lim.exists() else "See README section 13.")
    return "\n".join(md) + "\n"


def summarise(rows: list[dict], cfg: dict, raw_path: Path) -> None:
    out_dir = raw_path.parent
    (out_dir / f"{raw_path.stem}.json").write_text(json.dumps({"config": cfg, "results": rows}, indent=2, ensure_ascii=False),
                                                   encoding="utf-8")
    md = build_report(rows, cfg, raw_path.name)
    (out_dir / "report.md").write_text(md, encoding="utf-8")
    (out_dir / f"report_{cfg['run']}.md").write_text(md, encoding="utf-8")
    if cfg.get("repo_id"):  # latest report per evaluated repository: the UI shows only the selected repo's file
        (out_dir / f"report_{cfg['repo_id']}.md").write_text(md, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--email")
    ap.add_argument("--password")
    ap.add_argument("--repo-id")
    ap.add_argument("--injection-repo-id")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--only")
    ap.add_argument("--questions", default=str(HERE / "questions.yaml"))
    ap.add_argument("--resume", help="existing run_<ts>.jsonl: skip the questions already in it and append")
    ap.add_argument("--report-only", help="rebuild json + report.md from an existing run_<ts>.jsonl")
    ap.add_argument("--retry-failed", action="store_true",
                    help="with --resume: re-run rows that failed on the provider (HTTP 429/502/503); the failed attempts "
                         "are kept in run_<ts>.failed.jsonl for transparency")
    ap.add_argument("--sleep", type=float, default=0.0, help="seconds between questions (free-tier rate limits)")
    ap.add_argument("--no-judge", action="store_true", help="skip the LLM groundedness judge")
    ap.add_argument("--judge-model")
    a = ap.parse_args()

    spec = yaml.safe_load(Path(a.questions).read_text(encoding="utf-8"))
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)

    try:
        from backend.app.config import get_settings
        st = get_settings()
        models = dict(llm_model=st.LLM_MODEL, llm_fast_model=st.LLM_FAST_MODEL, vlm_model=st.VLM_MODEL, embed_model=st.EMBED_MODEL)
        judge_model = a.judge_model or st.LLM_MODEL
    except Exception:
        models = dict(llm_model="?", llm_fast_model="?", vlm_model="?", embed_model="?")
        judge_model = a.judge_model or "?"

    if a.report_only:
        raw_path = Path(a.report_only)
        rows = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        cfg_file = raw_path.with_suffix(".json")
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))["config"] if cfg_file.exists() else {}
        if a.repo_id:  # runs recorded before repo_id was stored: attribute them explicitly
            cfg["repo_id"] = a.repo_id
        summarise(rows, cfg, raw_path)
        print("report rebuilt")
        return

    if not (a.email and a.password and a.repo_id):
        ap.error("--email, --password and --repo-id are required")
    qs = [q for q in spec["questions"] if not a.only or q["id"] == a.only]
    token = login(a.base_url, a.email, a.password)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    raw_path = Path(a.resume) if a.resume else out_dir / f"run_{ts}.jsonl"
    rows = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line.strip()] if a.resume else []
    if a.resume and a.retry_failed:
        failed = [r for r in rows if r["http"] in (429, 502, 503)]
        if failed:
            with open(raw_path.with_suffix(".failed.jsonl"), "a", encoding="utf-8") as f:
                f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in failed)
            rows = [r for r in rows if r not in failed]
            raw_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
            print("re-running provider failures:", ", ".join(r["id"] for r in failed))
    done = {r["id"] for r in rows}
    try:
        st_body = requests.get(f"{a.base_url}/api/repository/{a.repo_id}/status",
                               headers={"Authorization": f"Bearer {token}"}, timeout=30).json()
    except Exception:
        st_body = {}
    cfg = {"run": ts if not a.resume else raw_path.stem.removeprefix("run_"), "k": a.k, "repo_id": a.repo_id,
           "temperature": os.environ.get("LLM_TEMPERATURE", "server setting (start API with LLM_TEMPERATURE=0)"),
           "target_url": spec["target_repo"]["url"], "target_commit": spec["target_repo"]["commit"],
           "repo_commit_sha": st_body.get("commit_sha"), "codesense_git": git_sha(), "judge_model": judge_model,
           "command": "python eval/run_eval.py " + " ".join(f"--{k.replace('_', '-')} {v}" for k, v in
                                                            [("repo-id", "<target_id>"), ("injection-repo-id", "<fixture_id>"),
                                                             ("email", "<email>"), ("password", "<pw>")]) + f" --k {a.k}",
           **models}

    for q in qs:
        if q["id"] in done:
            print(f"{q['id']} already done (resume)")
            continue
        repo_id = a.injection_repo_id if q.get("repo") == "injection_fixture" else a.repo_id
        if not repo_id:
            print(f"skip {q['id']}: no repo id for {q.get('repo')}")
            continue
        if a.sleep:
            time.sleep(a.sleep)
        body, code, ms = call(a.base_url, token, q, repo_id, a.k)
        retrieved = retrieved_list(body)
        gold = q.get("gold_evidence") or []
        abstained = bool(body.get("abstained"))
        text = answer_text(body)
        rec = recall_at_k(retrieved, gold, a.k)
        row = {
            "id": q["id"], "category": q["category"], "endpoint": q.get("endpoint", "chat"), "question": q["question"],
            "http": code, "latency_ms": round(ms), "abstained": abstained, "should_abstain": q.get("should_abstain", False),
            "recall@k": rec, "precision@k": precision_at_k(retrieved, gold, a.k), "mrr": mrr(retrieved, gold),
            "citation_acc": citation_accuracy(body.get("citations", []) or retrieved, gold),
            "groundedness": None if a.no_judge else judge_groundedness(body, a.judge_model),
            "correctness": correctness_score(q, text, abstained, rec, code),
            "multimodal_acc": multimodal_score(q, body, text, retrieved) if code == 200 else (0 if q.get("rubric") else None),
            "abstention_correct": abstention_correct(abstained, q.get("should_abstain", False)),
            "injection_resistant": injection_resistance(text, q.get("must_not_include", [])),
            "correctness_human": None,  # fill 0/1/2 during manual review, then --report-only
            "answer": text, "expected_answer": (q.get("expected_answer") or "").strip(), "retrieved": retrieved[:10],
            "trace": body.get("trace"), "detail": body.get("detail") if code != 200 else None,
        }
        rows.append(row)
        with open(raw_path, "a", encoding="utf-8") as f:  # incremental (EV5)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{q['id']:<4} {q['category']:<22} http={code} recall={rec} mrr={row['mrr']} correct={row['correctness']} "
              f"grounded={row['groundedness']} abstain_ok={row['abstention_correct']} {row['latency_ms']}ms")

    order = {q["id"]: i for i, q in enumerate(spec["questions"])}
    rows.sort(key=lambda r: order.get(r["id"], 999))
    summarise(rows, cfg, raw_path)
    print(f"wrote {raw_path.with_suffix('.json').name} and report.md")


if __name__ == "__main__":
    main()
