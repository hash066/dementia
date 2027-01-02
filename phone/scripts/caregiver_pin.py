"""Set or reset the caregiver PIN. Run on the hub machine; the hub can stay running."""

from __future__ import annotations

import argparse

from phone import caregiver_pin


def main() -> None:
    parser = argparse.ArgumentParser(description="Set a new caregiver PIN. The old one stops working at once.")
    parser.add_argument("--pin", help="4 to 8 digits. Leave out to get a random 6-digit PIN.")
    args = parser.parse_args()
    if args.pin is None:
        print(f"New caregiver PIN: {caregiver_pin.generate_pin()}")
        return
    try:
        caregiver_pin.set_pin(args.pin)
    except ValueError as exc:
        parser.error(str(exc))
    print("Caregiver PIN changed.")


if __name__ == "__main__":
    main()
