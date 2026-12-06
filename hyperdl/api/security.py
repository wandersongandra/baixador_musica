"""Seguranca da API web: autenticacao opcional, hosts permitidos e cabecalhos.

Variaveis de ambiente (todas opcionais):

* ``HYPERDL_TOKEN``          - se definida, toda a interface/API exige HTTP Basic
                               (qualquer usuario; a senha e o token).
* ``HYPERDL_ALLOWED_HOSTS``  - lista (separada por virgula) de valores aceitos no
                               cabecalho Host. Protege contra DNS rebinding.
* ``HYPERDL_ALLOW_INSECURE`` - ``1`` permite escutar fora do localhost sem token
                               (nao recomendado).
"""

import base64
import hmac
import os

from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1", "testserver")

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "font-src 'self' data:",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

SECURITY_HEADERS = {
    b"content-security-policy": CSP.encode(),
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
}


def get_token() -> str:
    return os.environ.get("HYPERDL_TOKEN", "").strip()


def is_loopback(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1", "[::1]")


def allowed_hosts() -> list[str]:
    raw = os.environ.get("HYPERDL_ALLOWED_HOSTS", "")
    custom = [h.strip() for h in raw.split(",") if h.strip()]
    if custom:
        return custom
    if get_token() or os.environ.get("HYPERDL_ALLOW_INSECURE") == "1":
        # Com token (ou modo inseguro explicito) o acesso por IP/dominio e esperado.
        return ["*"]
    return list(LOOPBACK_HOSTS)


class SecurityMiddleware:
    """ASGI puro: cabecalhos de seguranca + autenticacao Basic opcional."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        token = get_token()
        if token and not self._authorized(scope, token):
            response = PlainTextResponse(
                "Autenticacao necessaria",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Hyper Downloader"'},
            )
            await response(scope, receive, self._wrap_send(send))
            return

        await self.app(scope, receive, self._wrap_send(send))

    @staticmethod
    def _authorized(scope: Scope, token: str) -> bool:
        for key, value in scope.get("headers", []):
            if key == b"authorization":
                try:
                    scheme, _, data = value.decode("latin-1").partition(" ")
                    if scheme.lower() != "basic":
                        return False
                    _, _, password = base64.b64decode(data).decode("utf-8").partition(":")
                except Exception:
                    return False
                return hmac.compare_digest(password.encode(), token.encode())
        return False

    @staticmethod
    def _wrap_send(send: Send) -> Send:
        async def wrapped(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                for k, v in SECURITY_HEADERS.items():
                    if k not in present:
                        headers.append((k, v))
                message = {**message, "headers": headers}
            await send(message)

        return wrapped


def install(app) -> None:
    """Registra os middlewares (a ordem importa: Host valida antes do token)."""
    app.add_middleware(SecurityMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts())
