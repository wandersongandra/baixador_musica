# Hyper Downloader

Baixa áudio e vídeo do YouTube (via `yt-dlp` + FFmpeg) e separa álbuns em faixas
detectando os silêncios. Funciona pela linha de comando (CLI) e por uma interface
web local (FastAPI).

- [Instalação](#instalação)
- [Interface web](#interface-web)
- [Linha de comando](#linha-de-comando)
- [Variáveis de ambiente](#variáveis-de-ambiente)
- [API](#api)
- [Testes e lint](#testes-e-lint)
- [Documentação detalhada](#documentação-detalhada)
- [Aviso legal](#aviso-legal)

## Funcionalidades

**Download**
- Áudio em MP3, M4A, AAC, FLAC, OPUS, WAV e Vorbis, com qualidade de 0 (melhor) a 9.
- Vídeo até 2160p.
- Playlists inteiras ou itens escolhidos (`--playlist-items "1-10, 15"`).
- Busca por texto (`ytsearch5:nome da música`) e várias URLs de uma vez.
- SponsorBlock, metadados e capa embutidos, histórico para não repetir downloads.
- Cookies do navegador para vídeos com restrição de idade (somente CLI).

**Separação de faixas**
- Detecta silêncios com `silencedetect` do FFmpeg e corta cada faixa.
- Limite de silêncio fixo ou adaptativo (calculado pelo volume médio).
- Margens de entrada/saída, duração mínima de faixa, bitrate e formato de saída.
- Processa pastas inteiras (`--recursive`).

**Interface web**
- Abas Baixar, Separar faixas e Arquivos.
- Fila de processos com progresso, velocidade, tempo restante e cancelamento.
- Arrastar e soltar áudio para o separador; navegador de arquivos com download.

## Instalação

Requisitos: Python 3.10 ou superior e FFmpeg (com `ffprobe`) no `PATH`.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                 # opcional: cria os comandos hyperdl-*
```

Instalação de desenvolvimento (testes e lint): `pip install -r requirements-dev.txt && pip install -e .`

As versões em `requirements.txt` estão fixadas nas que foram testadas. O YouTube muda
com frequência e o `yt-dlp` precisa acompanhar: quando um download falhar com erro 403 ou
"Unable to extract", rode `pip install -U yt-dlp`, execute os testes e atualize a linha.

## Interface web

```bash
python run_server.py             # ou: hyperdl-server
```

Abra http://127.0.0.1:8000.

| Opção | Descrição |
|---|---|
| `--host` | Endereço de escuta (padrão `127.0.0.1`) |
| `--port` | Porta (padrão `8000`) |
| `--reload` | Recarrega ao editar o código (desenvolvimento) |
| `--allow-insecure-remote` | Escuta fora do localhost sem senha (não recomendado) |

**A interface não tem contas de usuário.** Por segurança, o servidor só aceita escutar
fora do `localhost` se a variável `HYPERDL_TOKEN` estiver definida; nesse caso o
navegador pede uma senha (HTTP Basic, qualquer usuário, senha = token):

```bash
export HYPERDL_TOKEN="uma-senha-longa-e-aleatoria"
python run_server.py --host 0.0.0.0 --port 8000
```

Use isso apenas atrás de HTTPS (por exemplo, Cloudflare Tunnel, ver
[docs/CLOUDFLARE.md](docs/CLOUDFLARE.md)), porque a senha trafega a cada requisição.

Pela web só é possível ler e gravar nas pastas `downloads/` e `separado/`. Apenas URLs de
YouTube são aceitas (configurável, ver abaixo).

## Linha de comando

### Download (`hyperdl-youtube` ou `baixar_audio_youtube.py`)

```bash
python baixar_audio_youtube.py "https://www.youtube.com/watch?v=..."
python baixar_audio_youtube.py --audio-format flac --audio-quality 0 URL
python baixar_audio_youtube.py --mode video --video-quality 1080 URL
python baixar_audio_youtube.py --playlist --sponsorblock "https://www.youtube.com/playlist?list=..."
python baixar_audio_youtube.py --batch links.txt --archive historico.txt
python baixar_audio_youtube.py --simulate URL        # testa sem baixar
```

| Opção | Descrição |
|---|---|
| `-m, --mode` | `audio` (padrão) ou `video` |
| `-af, --audio-format` | `mp3`, `m4a`, `aac`, `flac`, `opus`, `wav`, `vorbis` |
| `-aq, --audio-quality` | `0` (melhor) a `9` (pior) |
| `-vq, --video-quality` | `best`, `2160`, `1440`, `1080`, `720`, `480`, `360` |
| `-o, --output` | Pasta de saída (padrão `downloads/`) |
| `-p, --playlist` / `--playlist-items` | Playlist inteira / itens (ex.: `1-10, 15, 20-`) |
| `--sponsorblock` | Remove patrocínios, intros e outros |
| `-a, --archive` | Arquivo de histórico (não repete downloads) |
| `--cookies-from-browser` | `chrome`, `edge`, `firefox`, `brave`, ... |
| `-r, --retries` / `-c, --concurrent` | Tentativas por vídeo (10) / fragmentos paralelos (4) |
| `--simulate` | Simula sem baixar |

### Separar faixas (`hyperdl-split` ou `separar_faixas_audio.py`)

```bash
python separar_faixas_audio.py album.mp3
python separar_faixas_audio.py musica1.flac --recursive ./albums
python separar_faixas_audio.py album.mp3 --threshold -35dB --format flac
python separar_faixas_audio.py album.mp3 --adaptive --bitrate 192k --lead-in 0.3 --lead-out 0.3
```

| Opção | Descrição | Padrão |
|---|---|---|
| `-t, --threshold` | Limite de silêncio em dB (ex.: `-40dB`) | `-40dB` |
| `-ms, --min-silence` | Silêncio mínimo para cortar (s) | `1.0` |
| `--min-track` | Duração mínima da faixa (s) | `5.0` |
| `--lead-in` | Áudio mantido **antes** do primeiro som da faixa seguinte (s) | `0.15` |
| `--lead-out` | Áudio mantido **depois** do último som da faixa (s) | `0.15` |
| `-f, --format` | `mp3`, `flac`, `m4a`, `aac`, `opus`, `wav`, `ogg` | `mp3` |
| `--bitrate` | Bitrate de saída (ex.: `192k`) | automático |
| `--prefix` / `--digits` | Nome das faixas (`faixa_01.mp3`) | `faixa` / `2` |
| `--adaptive` | Calcula o limite pelo volume médio | desligado |
| `--recursive` | Procura em subpastas | desligado |

O prefixo aceita só letras, números, `_` e `-`; o limite aceita só números em dB.

## Variáveis de ambiente

Todas são opcionais.

| Variável | Efeito |
|---|---|
| `HYPERDL_TOKEN` | Senha de acesso (HTTP Basic) à interface/API web |
| `HYPERDL_DATA_DIR` | Onde ficam `downloads/`, `separado/` e `settings.json` (padrão: raiz do projeto) |
| `HYPERDL_ALLOWED_DOMAINS` | Domínios aceitos pela API web, separados por vírgula (padrão: `youtube.com,youtu.be,youtube-nocookie.com`) |
| `HYPERDL_ALLOWED_HOSTS` | Valores aceitos no cabeçalho `Host` (proteção contra DNS rebinding) |
| `HYPERDL_MAX_RUNNING` | Processos simultâneos (padrão `2`; os demais ficam na fila) |

## API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/health` | Estado do servidor e dependências |
| `GET` | `/api/defaults` | Valores padrão e formatos aceitos |
| `GET`/`PUT` | `/api/settings` | Lê/atualiza preferências (PUT parcial) |
| `POST` | `/api/download` | Enfileira download `{urls, mode, ...}` |
| `POST` | `/api/split` | Enfileira separação `{file, threshold, ...}` |
| `GET` | `/api/jobs` | Lista processos |
| `GET` | `/api/jobs/{id}` | Detalhes de um processo |
| `POST` | `/api/jobs/{id}/cancel` | Cancela |
| `DELETE` | `/api/jobs/{id}` | Remove |
| `GET` | `/api/files?rel=downloads` | Lista arquivos (só `downloads/` e `separado/`) |
| `POST` | `/api/files/upload` | Envia um áudio (até 500 MB) |
| `GET` | `/api/files/download?path=...` | Baixa um arquivo |

Códigos de erro: `422` parâmetros inválidos (URL fora da lista, pasta fora de
`downloads/`/`separado/`, prefixo ou limite inválido), `403` caminho fora da área
permitida, `429` muitos processos ativos, `401` senha ausente/errada.

```bash
curl -X POST http://127.0.0.1:8000/api/download \
  -H "Content-Type: application/json" \
  -d '{"urls": ["https://www.youtube.com/watch?v=..."], "mode": "audio", "audio_format": "mp3"}'
```

## Testes e lint

```bash
python -m pytest -q
ruff check .
```

Os testes de separação geram áudio sintético com FFmpeg e usam apenas pastas
temporárias; nada é gravado no projeto. Sem FFmpeg, esses testes são pulados.

## Documentação detalhada

- [docs/ARQUITETURA.md](docs/ARQUITETURA.md): módulos, fluxo de um download e de uma separação.
- [docs/SEGURANCA.md](docs/SEGURANCA.md): ameaças, o que foi corrigido e como publicar com segurança.
- [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md): o que dá (e não dá) para rodar na Cloudflare, custos e passo a passo.
- [CHANGELOG.md](CHANGELOG.md)

## Solução de problemas

| Problema | Solução |
|---|---|
| "FFmpeg não encontrado" | Instale o FFmpeg e garanta que está no `PATH` |
| Download falha com 403 / "Unable to extract" | `pip install -U yt-dlp` |
| "Sign in to confirm you're not a bot" | O YouTube bloqueia IPs de datacenter; use `--cookies-from-browser` (CLI) ou rode na sua rede residencial |
| Vídeo com restrição de idade | `--cookies-from-browser chrome` |
| Erro 429 | Aguarde alguns minutos ou use `--proxy` |
| "Nenhuma faixa detectada" | Aumente o limite (ex.: `-30dB`) ou reduza o silêncio mínimo |
| `422 URL não permitida` na web | Só YouTube por padrão; ajuste `HYPERDL_ALLOWED_DOMAINS` |

## Aviso legal

Uso pessoal. Baixar conteúdo protegido por direitos autorais pode violar os Termos de
Serviço do YouTube e a legislação de direitos autorais do seu país. Baixe apenas
conteúdo seu, em domínio público, com licença livre ou com permissão do detentor.
