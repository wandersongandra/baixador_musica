"""Entry point do servidor web."""

import argparse
import os
import sys

import uvicorn

from hyperdl.api.security import get_token, is_loopback


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hyperdl-server", description="Hyper Downloader Web")
    parser.add_argument("--host", default="127.0.0.1", help="Endereco (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Porta (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Recarregar automaticamente (desenvolvimento)")
    parser.add_argument(
        "--allow-insecure-remote",
        action="store_true",
        help="Permite escutar fora do localhost SEM HYPERDL_TOKEN (nao recomendado)",
    )
    parser.add_argument("--no-reload", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if not is_loopback(args.host) and not get_token():
        if not args.allow_insecure_remote:
            print(
                f"ERRO: escutar em '{args.host}' expoe o servidor a rede e a API nao tem "
                "login.\nDefina a variavel HYPERDL_TOKEN (senha de acesso) ou use "
                "--allow-insecure-remote se souber o que esta fazendo.",
                file=sys.stderr,
            )
            return 2
        os.environ["HYPERDL_ALLOW_INSECURE"] = "1"

    uvicorn.run(
        "hyperdl.api.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload and not args.no_reload,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
