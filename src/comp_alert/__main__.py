import argparse


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="comp-alert", description="A polite eye-rest reminder for Windows."
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="run minutes as seconds, to try a full cycle quickly",
    )
    options = parser.parse_args()

    from .app import run

    return run(options.fast)


if __name__ == "__main__":
    raise SystemExit(main())
