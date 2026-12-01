"""Run the golden set against the real agent and write a report.

    uv run python -m evals.run                     # all cases -> evals/report.md
    uv run python -m evals.run --only top-actor    # one or more case ids
    uv run python -m evals.run --model claude-sonnet-5-5 --effort low

Each run calls Claude for real (a few cents for the whole set on Haiku 5.5).
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.agent import run_agent
from app.config import get_settings
from app.executor import run_sql
from evals.cases import CASES, Case
from evals.score import results_match

REPORT = Path(__file__).parent / "report.md"


@dataclass
class TurnResult:
    question: str
    passed: bool
    asked: bool  # ended with a clarifying question (no SQL ran)
    sql: str | None
    answer: str


@dataclass
class CaseResult:
    case: Case
    turns: list[TurnResult] = field(default_factory=list)
    cost_usd: float = 0.0
    steps: int = 0
    retries: int = 0
    error: str | None = None  # the run itself failed (API error etc.)

    @property
    def passed(self) -> bool:
        return self.error is None and all(t.passed for t in self.turns)


def run_case(case: Case) -> CaseResult:
    out = CaseResult(case)
    history: list[Any] = []
    sql = None  # the conversation's latest successful query
    try:
        for turn in case.turns:
            res = run_agent(turn.question, history=history)
            history = res.messages
            out.cost_usd += res.cost_usd or 0.0
            out.steps += res.steps
            out.retries += res.retries
            # No new query: either a clarifying question, or an answer from the rows it
            # already has (then the earlier query is the one to score).
            asked = res.sql is None and res.answer.rstrip().endswith("?")
            sql = res.sql or sql
            if asked:
                passed = not turn.gold or turn.clarify_ok
            elif sql is None:
                passed = False
            else:
                pred = run_sql(sql)
                passed = any(
                    results_match(pred, run_sql(g), ordered=turn.ordered, top=turn.top)
                    for g in turn.gold
                )
            out.turns.append(TurnResult(turn.question, passed, asked, sql, res.answer))
            if not passed:
                break  # later turns build on this one; don't score them
    except Exception as e:  # report the failure and keep the rest of the run going
        out.error = f"{type(e).__name__}: {e}"
    return out


def report(results: list[CaseResult], seconds: float) -> str:
    s = get_settings()
    passed = sum(r.passed for r in results)
    lines = [
        "# Eval report",
        "",
        f"Model `{s.llm_model}`, effort `{s.llm_effort}`, {len(results)} cases, "
        f"{seconds:.0f}s, ${sum(r.cost_usd for r in results):.4f} total.",
        "",
        f"**Execution accuracy: {passed}/{len(results)} ({passed / len(results):.0%})**",
        "",
        "| Category | Passed | Avg steps | Retries |",
        "|---|---|---|---|",
    ]
    for cat in dict.fromkeys(r.case.category for r in results):
        rs = [r for r in results if r.case.category == cat]
        steps = sum(r.steps for r in rs) / len(rs)
        n = sum(r.passed for r in rs)
        lines.append(f"| {cat} | {n}/{len(rs)} | {steps:.1f} | {sum(r.retries for r in rs)} |")
    asked = [r.case.id for r in results if any(t.asked for t in r.turns)]
    lines += ["", f"Asked a clarifying question in: {', '.join(asked) or 'none'}."]

    failed = [r for r in results if not r.passed]
    if failed:
        lines += ["", "## Failures"]
    for r in failed:
        lines += ["", f"### {r.case.id} ({r.case.category})"]
        if r.error:
            lines.append(f"Run failed: `{r.error}`")
        for t in r.turns:
            mark = "pass" if t.passed else "FAIL"
            detail = f"SQL: `{t.sql}`" if t.sql else f"no SQL; replied: {t.answer}"
            lines += [f"- **{mark}** {t.question}", f"  - {detail}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="+", help="case ids to run")
    parser.add_argument("--model", help="override LLM_MODEL")
    parser.add_argument("--effort", help="override LLM_EFFORT")
    parser.add_argument("--workers", type=int, default=4, help="cases run in parallel")
    args = parser.parse_args()

    settings = get_settings()
    settings.llm_model = args.model or settings.llm_model
    settings.llm_effort = args.effort or settings.llm_effort
    cases = [c for c in CASES if not args.only or c.id in args.only]

    started = time.monotonic()
    with ThreadPoolExecutor(args.workers) as pool:
        results = []
        for r in pool.map(run_case, cases):
            print(f"{'pass' if r.passed else 'FAIL'}  {r.case.id}")
            results.append(r)
    text = report(results, time.monotonic() - started)
    REPORT.write_text(text)
    print(f"\n{text.splitlines()[4]}\nReport: {REPORT}")


if __name__ == "__main__":
    main()
