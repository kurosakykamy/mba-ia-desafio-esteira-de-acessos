"""Sobe a API da esteira de acessos em http://localhost:8000."""

import uvicorn

from esteira.api import app


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
