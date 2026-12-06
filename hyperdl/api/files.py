"""Router de arquivos: navegacao, download e upload."""

import re
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from hyperdl.core import splitter
from hyperdl.settings import data_dir

router = APIRouter(prefix="/api/files", tags=["files"])

BASE_DIR = data_dir()
UPLOAD_DIR = BASE_DIR / "downloads" / "uploads"
CONTENT_NAMES = ("downloads", "separado")
MAX_UPLOAD_MB = 500


def content_dirs() -> tuple[Path, ...]:
    """Unicas pastas que a API web pode ler/escrever (relativas a BASE_DIR)."""
    return tuple(BASE_DIR / name for name in CONTENT_NAMES)


def _is_within(target: Path, root: Path) -> bool:
    return target == root or root in target.parents


def resolve_content_path(rel: str) -> Path:
    """Resolve ``rel`` e garante que fica dentro de downloads/ ou separado/.

    Bloqueia traversal (``..``, ``..\\`` estilo Windows, caminhos absolutos
    fora da area, symlinks que escapam). Levanta ValueError se invalido.
    """
    # URLs podem carregar separadores Windows mesmo quando o servidor roda em
    # Linux; normalizar antes do pathlib mantem a mesma politica nos dois SOs.
    normalized = (rel or "").replace("\\", "/").strip()
    if not normalized or "\x00" in normalized:
        raise ValueError("Caminho vazio ou invalido")
    try:
        p = Path(normalized).expanduser()
        target = p.resolve() if p.is_absolute() else (BASE_DIR / p).resolve()
    except (RuntimeError, OSError) as e:
        raise ValueError("Caminho invalido") from e
    if not any(_is_within(target, root.resolve()) for root in content_dirs()):
        names = " ou ".join(f"{n}/" for n in CONTENT_NAMES)
        raise ValueError(f"Caminho fora da area permitida (use {names})")
    return target


def safe_resolve(rel: str) -> Path:
    """Como resolve_content_path, mas para uso em rotas (responde 403)."""
    try:
        return resolve_content_path(rel)
    except ValueError as e:
        raise HTTPException(403, str(e)) from e


def validate_output_dir(value: str) -> str:
    """Validador de pydantic para diretorios de saida enviados pela web."""
    resolve_content_path(value)
    return value


def sanitize_filename(name: str) -> str:
    name = Path(name or "arquivo").name
    name = re.sub(r'[^\w.\- ]', "_", name)
    return name.strip() or "arquivo"


def unique_path(dest: Path) -> Path:
    """Evita sobrescrever um upload anterior com o mesmo nome."""
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    for i in range(1, 1000):
        candidate = dest.with_name(f"{stem}_{i}{suffix}")
        if not candidate.exists():
            return candidate
    raise HTTPException(409, "Nao foi possivel gerar nome unico para o arquivo")


def _entry(child: Path) -> dict | None:
    try:
        st = child.stat()
    except OSError:
        return None
    return {
        "name": child.name,
        "path": child.relative_to(BASE_DIR).as_posix(),
        "is_dir": child.is_dir(),
        "size": st.st_size if child.is_file() else 0,
        "modified": st.st_mtime,
    }


@router.get("")
def list_files(rel: str = "", audio_only: bool = False):
    if not (rel or "").strip("/\\ "):
        # Raiz virtual: so as pastas de conteudo (nunca o codigo/config do app)
        entries = [
            e
            for root in content_dirs()
            if root.is_dir() and (e := _entry(root)) is not None
        ]
        return {"dir": "", "entries": entries}

    target = safe_resolve(rel)
    if not target.is_dir():
        raise HTTPException(404, "Diretorio nao encontrado")
    entries = []
    for child in sorted(target.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
        if child.name.startswith(".") or child.is_symlink():
            continue
        if (
            audio_only
            and not child.is_dir()
            and child.suffix.lower() not in splitter.AUDIO_EXTENSIONS
        ):
            continue
        entry = _entry(child)
        if entry is not None:
            entries.append(entry)
    return {"dir": rel, "entries": entries}


@router.get("/download")
def download_file(path: str = Query(...)):
    target = safe_resolve(path)
    if not target.is_file():
        raise HTTPException(404, "Arquivo nao encontrado")
    return FileResponse(target, filename=target.name)


@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    name = sanitize_filename(file.filename or "audio.bin")
    if Path(name).suffix.lower() not in splitter.AUDIO_EXTENSIONS:
        raise HTTPException(400, "Formato de audio nao suportado")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = unique_path(UPLOAD_DIR / name)
    name = dest.name
    bytes_written = 0
    with dest.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            bytes_written += len(chunk)
            if bytes_written > MAX_UPLOAD_MB * 1024 * 1024:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413, f"Arquivo excede {MAX_UPLOAD_MB}MB")
            out.write(chunk)

    return {
        "name": name,
        "path": dest.relative_to(BASE_DIR).as_posix(),
        "size": bytes_written,
    }
