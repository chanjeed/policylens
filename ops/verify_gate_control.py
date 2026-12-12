"""Exercise a release gate using fixed synthetic assertions.

The release workflow invokes this control in addition to application tests.
Only the selected gate uses a deliberately invalid control fixture.
"""

import argparse
import os
from collections.abc import Callable


def functional_control(demonstrate_failure: bool) -> bool:
    case_for_submission = ("case-A", "case-B" if demonstrate_failure else "case-A")
    return len(set(case_for_submission)) == 1


def security_control(demonstrate_failure: bool) -> bool:
    synthetic_canary = "SYNTHETIC_IDENTIFIER_CANARY"
    model_text = synthetic_canary if demonstrate_failure else "[masked]"
    return synthetic_canary not in model_text


def clinical_control(demonstrate_failure: bool) -> bool:
    recommendation = "denied" if demonstrate_failure else "pend_for_review"
    return recommendation in {"approve", "pend_for_review"}


CONTROLS: dict[str, Callable[[bool], bool]] = {
    "functional": functional_control,
    "security": security_control,
    "clinical": clinical_control,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gate", choices=CONTROLS)
    args = parser.parse_args()
    selected = os.environ.get("FAILED_GATE", "none")
    if selected != "none" and selected not in CONTROLS:
        parser.error("Unknown failing gate control selection")
    passed = CONTROLS[args.gate](selected == args.gate)
    print(f"{args.gate} synthetic control: {'PASS' if passed else 'BLOCK'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
