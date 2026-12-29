"""Run the scale viewer or replay an ADC capture."""
import sys

from desktop.app import main


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
