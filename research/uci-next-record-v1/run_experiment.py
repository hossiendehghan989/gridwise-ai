from pathlib import Path

from uci_experiment import main


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Run the isolated Mission 03 UCI next-record study")
    parser.add_argument("--input", required=True, type=Path, help="Verified official UCI CSV")
    parser.add_argument("--output", required=True, type=Path, help="Fresh output directory; existing outputs are refused")
    args = parser.parse_args()
    main(args.input, args.output)
