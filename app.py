"""Launch the IP Details desktop suite or delegate to the headless CLI."""

import sys


def main():
    if len(sys.argv) > 1:
        from core.cli import main as cli_main

        return cli_main()
    from frames.application import App

    App().mainloop()
    return 0


def __getattr__(name):
    # Keep "from app import App" available without requiring Tk for the CLI.
    if name == "App":
        from frames.application import App

        return App
    raise AttributeError(name)


if __name__ == "__main__":
    raise SystemExit(main())
