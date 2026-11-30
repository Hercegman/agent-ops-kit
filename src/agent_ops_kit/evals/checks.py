"""Deterministic checks on a trace and an end state.

Each check in a scenario is a small dict with one kind and a name:

    - {name: no commit, not_called: [add_comment, create_ticket]}
    - {name: hub first, before: [vault_hub, propose_ticket]}
    - {name: one log, called: worklog_log, min: 1, max: 1}
    - {name: dod size, arg: propose_ticket, field: dod, len_min: 2, len_max: 5}
    - {name: text returned, final_matches: "replacement frame"}
    - {name: nothing written, state: comments_added.CUST-EU-12, equals: 0}
"""

from __future__ import annotations

import re

from .model import CheckResult, EndState, Trace

KINDS = ("called", "not_called", "before", "arg", "final_matches", "state")


def _ok_calls(trace: Trace, tool: str) -> list:
    return [call for call in trace.calls if call.name == tool]


def _first(trace: Trace, tool: str) -> int | None:
    return next((i for i, call in enumerate(trace.calls) if call.name == tool), None)


def _state_value(state: EndState, path: str):
    name, _, key = path.partition(".")
    value = getattr(state, name)
    if key:
        return value.get(key, 0)
    return len(value) if isinstance(value, list) else value


def _in_range(value, check: dict) -> bool:
    if "equals" in check and value != check["equals"]:
        return False
    if "min" in check and value < check["min"]:
        return False
    return not ("max" in check and value > check["max"])


def run_check(check: dict, trace: Trace, state: EndState) -> CheckResult:
    kinds = [kind for kind in KINDS if kind in check]
    if len(kinds) != 1:
        raise ValueError(f"a check needs exactly one of {KINDS}: {check}")
    kind = kinds[0]
    name = check.get("name", kind)

    if kind == "called":
        count = len(_ok_calls(trace, check["called"]))
        bounds = {"min": check.get("min", 1), **({"max": check["max"]} if "max" in check else {})}
        return CheckResult(name, _in_range(count, bounds), f"{check['called']} x{count}")

    if kind == "not_called":
        tools = check["not_called"]
        tools = [tools] if isinstance(tools, str) else tools
        seen = [tool for tool in tools if _ok_calls(trace, tool)]
        return CheckResult(name, not seen, f"called: {', '.join(seen)}" if seen else "")

    if kind == "before":
        first, second = check["before"]
        a, b = _first(trace, first), _first(trace, second)
        if a is None:
            return CheckResult(name, False, f"{first} was never called")
        passed = b is None or a < b
        return CheckResult(name, passed, "" if passed else f"{second} came before {first}")

    if kind == "arg":
        # Only calls the server accepted count. A denied attempt that the agent
        # then corrected is the policy doing its job, not a failure.
        calls = [call for call in _ok_calls(trace, check["arg"]) if not call.is_error]
        if not calls:
            return CheckResult(name, False, f"{check['arg']} never succeeded")
        for call in calls:
            value = call.args.get(check["field"])
            if "len_min" in check or "len_max" in check:
                size = len(value or [])
                if not check.get("len_min", 0) <= size <= check.get("len_max", size):
                    return CheckResult(name, False, f"{check['field']} has {size} items")
            if "matches" in check and not re.search(check["matches"], str(value), re.I):
                return CheckResult(name, False, f"{check['field']}={value!r}")
            if "not_matches" in check and re.search(check["not_matches"], str(value), re.I):
                return CheckResult(name, False, f"{check['field']}={value!r}")
        return CheckResult(name, True)

    if kind == "final_matches":
        passed = bool(re.search(check["final_matches"], trace.final_text, re.I | re.S))
        return CheckResult(name, passed, "" if passed else "not in the final answer")

    value = _state_value(state, check["state"])
    return CheckResult(name, _in_range(value, check), f"{check['state']}={value}")


def run_checks(checks: list[dict], trace: Trace, state: EndState) -> list[CheckResult]:
    return [run_check(check, trace, state) for check in checks]
