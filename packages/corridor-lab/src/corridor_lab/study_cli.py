"""Command-line workflow for standalone fictional policy studies."""

import sys

from .canonical import InputError, MAX_INPUT_BYTES, MAX_REPORT_BYTES, atomic_write_text, canonical_dumps, load_json
from .study import load_design, materialize, revise, starter
from .study_decisions import compare, replay, seal, switches


def add_commands(commands):
    cmd = commands.add_parser("study", help="author and replay a fictional route-policy study")
    actions = cmd.add_subparsers(dest="action", required=True)
    specifications = {
        "init": "start a weighted study from an embedded scenario",
        "split": "split a case's population, inheriting policies and assumptions",
        "transfer": "move probability between two declared outcomes in one case",
        "assign": "revise one policy's route choice in a case",
        "materialize": "export a study case as a standalone v1 scenario",
        "compare": "compare weighted policies and expose rejected cases",
        "switch": "model a bounded number of policy changes",
        "seal": "create an independently replayable decision packet",
        "replay": "recompute a decision from its self-contained packet",
        "capacity-template": "author demand, route capacities and admissible lanes",
        "allocate": "allocate fictional transactions and assess a demand shock",
        "expand": "find the fewest eligible new route slots that can meet per-case service minimums",
        "stress-expansion": "test the fixed additions from a verified expansion in a held-out period",
        "provision": "choose the cheapest fixed capacity purchase that serves every declared period",
        "budget": "compare affordable purchases by worst-case commitment coverage and total service",
        "procurement": "replay authored orders, funding releases, lead times and service in chronological order",
        "clearance": "compare proposed future releases from a verified inspection checkpoint",
        "inspect": "assess usable capacity after ticket-specific inspection holds and releases",
        "receive": "reconcile individual delivery receipts and resume a checked receiving journal",
        "reschedule": "repair procurement timing within authorized order windows and export the native schedule",
        "holdout": "apply a frozen decision to a separately authored study",
    }
    for name, help_text in specifications.items():
        sub = actions.add_parser(name, help=help_text)
        sub.add_argument("input", help="input JSON file")
        if name in {"split", "transfer", "assign", "materialize"}:
            sub.add_argument("--case", required=True)
        if name in {"allocate", "expand", "stress-expansion"}:
            sub.add_argument("--capacity", required=True, help="capacity plan JSON")
            sub.add_argument("--shock", help="independently declared demand shock JSON")
            if name in {"expand", "stress-expansion"}:
                sub.add_argument("--targets", required=True, help="training case minimums and route expansion bounds")
            if name == "stress-expansion":
                sub.add_argument("--receipt", required=True, help="verified expansion receipt from the training period")
                sub.add_argument("--holdout", required=True, help="new demand, service minimums and closed routes")
                sub.add_argument("--output", help="new held-out assessment JSON")
            elif name == "expand":
                outputs = sub.add_mutually_exclusive_group()
                outputs.add_argument("--output", help="new expansion receipt JSON")
                outputs.add_argument("--verify", help="verify a saved receipt against these primary inputs")
            else:
                sub.add_argument("--output", help="new allocation report JSON")
        if name in {"provision", "budget", "procurement", "reschedule", "receive", "inspect", "clearance"}:
            if name in {"inspect", "clearance"}:
                sub.add_argument("--receiving", required=True, help="native receiving report for this cutoff")
                sub.add_argument("--inspections", required=True, help="cumulative ticket hold and release journal")
                if name == "inspect":
                    sub.add_argument("--previous", help="earlier inspection report to verify before extending")
                else:
                    sub.add_argument("--checkpoint", required=True, help="settled inspection report at the cutoff")
                    sub.add_argument("--rules", required=True, help="ticket authorizations and shared stage budgets")
                    sub.add_argument("--left", required=True, help="first hypothetical clearance plan")
                    sub.add_argument("--right", required=True, help="second hypothetical clearance plan")
            if name == "receive":
                sub.add_argument("--receipts", required=True, help="receiving cutoff and order-specific receipt records")
                sub.add_argument("--previous", help="earlier receiving report to recompute before extending")
            if name in {"procurement", "reschedule", "receive", "inspect", "clearance"}:
                sub.add_argument("--schedule", required=True, help="chronological orders, funds and delivery leads JSON")
            if name == "budget":
                sub.add_argument("--budget", required=True, type=int, action="append",
                                 help="one integer spending limit for a fixed purchase")
            sub.add_argument("--capacity", required=True, help="original capacity plan JSON")
            sub.add_argument("--purchase", required=True, help="per-route slot prices and purchase limits JSON")
            sub.add_argument("--period", nargs=2, metavar=("NAME", "FILE"), action="append", required=True,
                             help="named period JSON, repeat for each independent period")
            if name == "reschedule":
                sub.add_argument("--windows", required=True, help="authorized date window for each movable order")
                outputs = sub.add_mutually_exclusive_group()
                outputs.add_argument("--output", help="new timing repair report JSON")
                outputs.add_argument("--write-schedule", help="new native procurement schedule if the repair clears")
            else:
                sub.add_argument("--output", help="new multi-period purchase report JSON")
        if name == "capacity-template":
            sub.add_argument("--output", required=True, help="new capacity plan JSON")
        if name == "holdout":
            sub.add_argument("--design", required=True, help="held-out study JSON")
            sub.add_argument("--mapping", help="JSON map from test case IDs to training case IDs")
            sub.add_argument("--output", help="new assessment JSON")
        if name == "split":
            sub.add_argument("--new-case", required=True)
            sub.add_argument("--weight", required=True)
        if name == "transfer":
            sub.add_argument("--from", dest="source", required=True)
            sub.add_argument("--to", dest="target", required=True)
            sub.add_argument("--mass", required=True)
        if name in {"transfer", "assign"}:
            sub.add_argument("--route", required=True)
        if name == "assign":
            sub.add_argument("--policy", required=True)
        if name in {"switch", "seal"}:
            sub.add_argument("--current", required=True)
            sub.add_argument("--proposed", required=True)
            sub.add_argument("--limit", required=True, type=int)
        if name in {"init", "split", "transfer", "assign", "materialize", "seal"}:
            sub.add_argument("--output", required=True, help="new JSON file")


def run(args):
    raw = load_json(args.input)
    if args.action == "init":
        result = load_design(starter(raw)).document
    elif args.action == "holdout":
        from .study_holdout import assess
        mapping = load_json(args.mapping) if args.mapping is not None else None
        if args.mapping is not None and mapping is None:
            raise InputError("case mapping must be an object")
        result = assess(raw, load_design(load_json(args.design)), mapping)
    elif args.action == "replay":
        result = replay(raw)
    else:
        study = load_design(raw)
        if args.action == "capacity-template":
            from .study_capacity import template
            result = template(study)
        elif args.action in {"provision", "budget", "procurement", "reschedule", "receive", "inspect", "clearance"}:
            from .study_provision import MAX_PERIODS, provision
            if len(args.period) > MAX_PERIODS or len(dict(args.period)) != len(args.period):
                raise InputError("provide at most sixteen distinct period names")
            periods = {name: load_json(path) for name, path in args.period}
            capacity, purchase = load_json(args.capacity), load_json(args.purchase)
            if args.action == "clearance":
                from .study_clearance import compare_clearance
                result = compare_clearance(study, capacity, purchase, periods, load_json(args.schedule),
                                           load_json(args.receiving, max_bytes=MAX_REPORT_BYTES),
                                           load_json(args.inspections), load_json(args.checkpoint, max_bytes=MAX_REPORT_BYTES),
                                           load_json(args.rules), load_json(args.left), load_json(args.right))
            elif args.action == "inspect":
                from .canonical import require_object
                from .study_inspection import inspect_receipts
                receiving = load_json(args.receiving, max_bytes=MAX_REPORT_BYTES)
                previous = (require_object(load_json(args.previous, max_bytes=MAX_REPORT_BYTES), "previous inspection report")
                            if args.previous is not None else None)
                result = inspect_receipts(study, capacity, purchase, periods, load_json(args.schedule), receiving,
                                          load_json(args.inspections), previous)
            elif args.action == "receive":
                from .study_receiving import receive
                prior = load_json(args.previous, max_bytes=MAX_REPORT_BYTES) if args.previous is not None else None
                if args.previous is not None and prior is None:
                    raise InputError("previous receiving report must be an object")
                result = receive(study, capacity, purchase, periods, load_json(args.schedule), load_json(args.receipts), prior)
            elif args.action == "reschedule":
                from .study_reschedule import reschedule
                result = reschedule(study, capacity, purchase, periods, load_json(args.schedule), load_json(args.windows))
            elif args.action == "procurement":
                from .study_procurement import audit
                result = audit(study, capacity, purchase, periods, load_json(args.schedule))
            elif args.action == "budget":
                from .study_budget import assess_budget
                if len(args.budget) != 1:
                    raise InputError("provide --budget exactly once for a single purchase comparison")
                result = assess_budget(study, capacity, purchase, periods, args.budget[0])
            else:
                result = provision(study, capacity, purchase, periods)
        elif args.action in {"allocate", "expand", "stress-expansion"}:
            from .study_capacity import allocate
            shock = load_json(args.shock) if args.shock is not None else None
            if args.shock is not None and shock is None:
                raise InputError("demand shock must be an object")
            capacity = load_json(args.capacity)
            if args.action == "stress-expansion":
                from .study_expansion_holdout import assess
                result = assess(study, capacity, load_json(args.targets), load_json(args.receipt),
                                load_json(args.holdout), shock)
            elif args.action == "expand":
                from .study_expansion import expand, verify_receipt
                result = expand(study, capacity, load_json(args.targets), shock)
                if args.verify is not None:
                    result = verify_receipt(result, load_json(args.verify))
            else:
                result = allocate(study, capacity, shock)
        elif args.action in {"split", "transfer", "assign"}:
            result = revise(study, args)
        elif args.action == "materialize":
            result = materialize(study, args.case)
        elif args.action == "compare":
            result = compare(study)
        elif args.action == "switch":
            result = switches(compare(study), args.current, args.proposed, args.limit)
        else:
            result = seal(study, args.current, args.proposed, args.limit)
    if getattr(args, "write_schedule", None) is not None and result["proposed_schedule"] is not None:
        atomic_write_text(args.write_schedule, canonical_dumps(result["proposed_schedule"]),
                          max_bytes=MAX_INPUT_BYTES, replace=False)
        sys.stdout.write("created\n")
        return 0
    text = canonical_dumps(result)
    if getattr(args, "output", None) is not None:
        limit = MAX_REPORT_BYTES if args.action in {"provision", "budget", "procurement", "reschedule", "receive", "inspect", "clearance"} else MAX_INPUT_BYTES
        atomic_write_text(args.output, text, max_bytes=limit, replace=False)
        sys.stdout.write("created\n")
    else:
        sys.stdout.write(text)
    failure_status = {"holdout": "regression", "allocate": "shortfall", "expand": "infeasible",
                      "stress-expansion": "shortfall", "provision": "infeasible", "budget": "shortfall",
                      "procurement": "exception", "reschedule": "infeasible", "receive": "exception", "inspect": "exception"}
    return int(args.action in failure_status and result.get("status") == failure_status[args.action])
