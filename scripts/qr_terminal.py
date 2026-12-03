"""Print a scannable QR code and clickable URL inside a Windows/POSIX terminal."""

from __future__ import annotations

import argparse
import sys


def render_qr_ascii(url: str) -> str:
    """Render a compact UTF-8 block QR matrix if qrcode is installed, else clean ASCII card."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("QR URL must not be empty")
    try:
        import io  # noqa: PLC0415

        import qrcode  # type: ignore[import-not-found]

        qr = qrcode.QRCode(border=2)
        qr.add_data(cleaned)
        qr.make(fit=True)
        buf = io.StringIO()
        qr.print_ascii(out=buf, invert=True)
        return buf.getvalue().rstrip("\n")
    except Exception:  # noqa: BLE001
        border = "+" + "-" * (len(cleaned) + 4) + "+"
        return "\n".join([border, f"|  {cleaned}  |", border])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print investor QR code for VaaniSetu live URL.")
    parser.add_argument("url", help="Target HTTPS URL (e.g. https://vaanisetu.pages.dev/?backend=...)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    print(render_qr_ascii(args.url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
