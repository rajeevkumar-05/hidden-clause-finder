"""Command line:  python -m trapgraph <command>

  check                         pre-flight check (Python, Relate, RAM, Ollama, model)
  audit [--extractor X]         run an audit on the synthetic pack (or --pack FOLDER)
  findings                      list findings and their status
  decide ID ACTION [REASON]     ACTION = redline | accept | reject | escalate
  redline                       write out/redline_draft.md (only after every finding is decided)
  eval [--extractor X]          score an extractor against data/answer_key.json
"""
from __future__ import annotations

import argparse
import sys

from .graph import TrapGraph
from .pipeline import DEFAULT_PACK, OUT


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="trapgraph", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    a = sub.add_parser("audit")
    a.add_argument("--extractor", default="hybrid", choices=["hybrid", "ollama", "groq", "rules"])
    a.add_argument("--pack", default=str(DEFAULT_PACK))
    a.add_argument("--no-cache", action="store_true")
    sub.add_parser("findings")
    d = sub.add_parser("decide")
    d.add_argument("finding_id")
    d.add_argument("action", choices=["redline", "accept", "reject", "escalate"])
    d.add_argument("reason", nargs="?", default="")
    sub.add_parser("redline")
    e = sub.add_parser("eval")
    e.add_argument("--extractor", default="hybrid", choices=["hybrid", "ollama", "groq", "rules"])
    e.add_argument("--no-cache", action="store_true")
    args = p.parse_args(argv)

    if args.cmd == "check":
        from .preflight import check
        return check()
    if args.cmd == "eval":
        from .evaluate import evaluate, print_result
        print_result(evaluate(args.extractor, use_cache=not args.no_cache))
        return 0
    with TrapGraph() as g:
        if args.cmd == "audit":
            from .pipeline import run_audit
            r = run_audit(g, args.pack, args.extractor, use_cache=not args.no_cache,
                          progress=lambda i, n, name, stage: print(f"  {stage} {i + 1}/{n}: {name}"))
            print(f"\n{r['graph']['findings']} findings from {r['documents']} documents "
                  f"in {r['timings_measured']['total_s']}s. Review them in the app or with `findings`.")
        elif args.cmd == "findings":
            for f in g.findings():
                print(f"{f['id']}  {f['severity']:<6} {f['status']:<20} {f['title']} - {f['vendor']}")
                print(f"      {' -> '.join(f['chain'])}")
        elif args.cmd == "decide":
            print(g.decide(args.finding_id, args.action, args.reason, decided_by="founder (cli)"))
        elif args.cmd == "redline":
            from .redline import GateClosed, build_redline
            try:
                text = build_redline(g)
            except GateClosed as ex:
                print(ex)
                return 1
            OUT.mkdir(exist_ok=True)
            (OUT / "redline_draft.md").write_text(text, encoding="utf-8")
            print(f"Draft written to {OUT / 'redline_draft.md'} (not sent).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
