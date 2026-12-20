"""Read-only distribution diagnostics for a finite, fictional outcome tree."""
from decimal import Decimal

from .analysis import _evaluations, _table
from .canonical import decimal_text, local_decimal_context, require_decimal

ZERO = Decimal(0)
ONE = Decimal(1)
VIEWS = {
    "delivery-latency": "Conditional delivery latency (successful outcomes only).",
    "failure-latency": "Conditional time to recognize failure, not time to recover.",
    "recovery-lag": "Conditional time from failure recognition until recovery completes.",
    "loss-tail": "Average principal loss in the worst declared probability mass, including zero-loss states.",
    "delay-tail": "Average final resolution time in the slowest declared probability mass.",
    "resolution-spread": "Weighted variance, standard deviation and mean absolute deviation of final resolution time.",
    "deadline-states": "Partition the probability mass at the deadline into disjoint operational states.",
    "unresolved-outlook": "Remaining time and deadline delivery among outcomes still unresolved at the checkpoint.",
    "recovery-target": "Earliest time that expected sender-currency recovery reaches a declared amount.",
    "overrun": "Expected hours beyond the deadline, with separate late delivery and failure-resolution contributions.",
    "recovery-cash": "Probability-weighted recovery cash received by the deadline versus still to come.",
    "loss-attribution": "Identify the largest contributors to expected principal loss and each one's share.",
}
QUANTILES = {"delivery-latency", "failure-latency", "recovery-lag"}
TAILS = {"loss-tail", "delay-tail"}


def weighted_quantile(points, fraction, mass):
    if not mass:
        return None
    cumulative = ZERO
    for value, weight in sorted(points):
        cumulative += weight
        if cumulative >= mass * fraction:
            return value
    raise AssertionError("incomplete outcome mass")


def tail_mean(points, fraction):
    remaining, subtotal = fraction, ZERO
    for value, weight in sorted(points, reverse=True):
        taken = min(remaining, weight)
        subtotal += taken * value
        remaining -= taken
        if not remaining:
            break
    return subtotal / fraction


def _unresolved(outcomes, checkpoint, deadline):
    pending = [o for o in outcomes if o.resolution_hours > checkpoint]
    mass = sum((o.probability for o in pending), ZERO)
    recovering = sum((o.probability for o in pending
                      if o.completion == "failure" and o.delay_hours <= checkpoint), ZERO)
    timely = sum((o.probability for o in pending
                  if o.completion == "success" and o.delay_hours <= deadline), ZERO)
    remaining = sum((o.probability * (o.resolution_hours - checkpoint) for o in pending), ZERO)
    return {"at_hours": checkpoint, "deadline_hours": deadline, "unresolved_probability": mass,
            "conditional_recovery_pending": recovering / mass if mass else None,
            "conditional_delivery_by_deadline": timely / mass if mass else None,
            "conditional_mean_remaining_hours": remaining / mass if mass else None}


def _recovery_target(outcomes, amount, currency):
    events = {}
    for outcome in outcomes:
        if outcome.completion == "failure":
            time = outcome.resolution_hours
            events[time] = events.get(time, ZERO) + outcome.probability * outcome.recovery_amount_send
    earliest = ZERO if amount == ZERO else None
    recovered = ZERO
    for time, value in sorted(events.items()):
        recovered += value
        if earliest is None and recovered >= amount:
            earliest = time
    return {"send_currency": currency, "target_expected_recovery_send": amount,
            "maximum_expected_recovery_send": recovered, "earliest_hours": earliest,
            "status": "reached" if earliest is not None else "unreachable"}


def risk_report(scenario, view, probability=None, *, at_hours=None, amount=None):
    tx = scenario.transaction
    rows = []
    fraction = None
    if view in QUANTILES | TAILS:
        fraction = require_decimal(probability, "probability", positive=True, maximum=ONE)
    if view == "unresolved-outlook":
        at_hours = require_decimal(at_hours, "at-hours", minimum=ZERO)
    if view == "recovery-target":
        amount = require_decimal(amount, "amount", minimum=ZERO)
    with local_decimal_context():
        for ev in _evaluations(scenario):
            outcomes = ev.route.outcomes
            key = {"route_id": ev.route.route_id}
            if view in QUANTILES:
                states = [o for o in outcomes if (o.completion == "success") == (view == "delivery-latency")]
                points = [(o.recovery_delay_hours if view == "recovery-lag" else o.delay_hours, o.probability) for o in states]
                mass = sum((p for _, p in points), ZERO)
                result = {"state_probability": mass, "quantile": fraction,
                          "conditional_quantile_hours": weighted_quantile(points, fraction, mass),
                          "conditional_mean_hours": sum((v*p for v,p in points), ZERO) / mass if mass else None}
            elif view in TAILS:
                loss = view == "loss-tail"
                points = [((tx.send_amount-o.recovery_amount_send if o.completion == "failure" else ZERO)
                           if loss else o.resolution_hours, o.probability) for o in outcomes]
                result = {"tail_mass": fraction, "unit": tx.send_currency if loss else "hours",
                          "worst_tail_mean": tail_mean(points, fraction)}
            elif view == "resolution-spread":
                mean = ev.expected_completion_time_hours
                variance = sum((o.probability*(o.resolution_hours-mean)**2 for o in outcomes), ZERO)
                result = {"mean_hours": mean, "variance_hours_squared": variance, "standard_deviation_hours": variance.sqrt(),
                          "mean_absolute_deviation_hours": sum((o.probability*abs(o.resolution_hours-mean) for o in outcomes), ZERO)}
            elif view == "unresolved-outlook":
                result = _unresolved(outcomes, at_hours, tx.deadline_hours)
            elif view == "recovery-target":
                result = _recovery_target(outcomes, amount, tx.send_currency)
            elif view == "deadline-states":
                result = dict.fromkeys(("delivered", "failure_resolved", "recovery_pending", "outcome_not_yet_known"), ZERO)
                for o in outcomes:
                    state = ("outcome_not_yet_known" if o.delay_hours > tx.deadline_hours else
                             "delivered" if o.completion == "success" else
                             "failure_resolved" if o.resolution_hours <= tx.deadline_hours else "recovery_pending")
                    result[state] += o.probability
            elif view == "overrun":
                result = {"delivery_overrun_hours": ZERO, "failure_overrun_hours": ZERO}
                mass = ZERO
                for o in outcomes:
                    if o.resolution_hours > tx.deadline_hours:
                        mass += o.probability
                        result["delivery_overrun_hours" if o.completion == "success" else "failure_overrun_hours"] += o.probability*(o.resolution_hours-tx.deadline_hours)
                total = result["delivery_overrun_hours"] + result["failure_overrun_hours"]
                result["late_probability"] = mass
                result["mean_overrun_if_late_hours"] = total / mass if mass else None
            elif view == "recovery-cash":
                by_cutoff = sum((o.recovery_amount_send*o.probability for o in outcomes
                                 if o.completion == "failure" and o.resolution_hours <= tx.deadline_hours), ZERO)
                result = {"send_currency": tx.send_currency, "received_by_deadline_send": by_cutoff,
                          "received_after_deadline_send": ev.expected_recovery_amount_send - by_cutoff,
                          "total_expected_recovery_send": ev.expected_recovery_amount_send}
            elif view == "loss-attribution":
                denom = ev.expected_failure_recovery_cost_send
                for o in sorted(outcomes, key=lambda o: (-(o.probability*(tx.send_amount-o.recovery_amount_send))
                                if o.completion == "failure" else ZERO, o.outcome_id)):
                    value = o.probability*(tx.send_amount-o.recovery_amount_send) if o.completion == "failure" else ZERO
                    rows.append({**key, "outcome_id": o.outcome_id, "send_currency": tx.send_currency,
                                 "weighted_loss_send": decimal_text(value), "loss_share": decimal_text(value/denom) if denom else None})
                continue
            else:
                raise ValueError("unknown distribution view")
            rows.append({**key, **{k: decimal_text(v) if isinstance(v, Decimal) else v for k, v in result.items()}})
    return _table(scenario, view, list(rows[0]), rows, VIEWS[view] + " Declared synthetic outcomes only; no forecast.")
