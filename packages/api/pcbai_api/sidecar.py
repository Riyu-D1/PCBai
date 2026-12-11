"""Executable localhost API entry point for desktop sidecar builds."""

from __future__ import annotations

import os


def main() -> None:
    import uvicorn

    host = os.environ.get("PCBAI_SIDECAR_HOST", "127.0.0.1")
    port = int(os.environ.get("PCBAI_SIDECAR_PORT", "8765"))
    uvicorn.run("pcbai_api.app:app", host=host, port=port, reload=False, access_log=False)


if __name__ == "__main__":
    main()
