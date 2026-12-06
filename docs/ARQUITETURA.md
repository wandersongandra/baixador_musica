# Arquitetura

```
hyperdl/
  core/      motores, sem dependência de interface
    downloader.py   yt-dlp: configuração, progresso, playlists, histórico, lista de URLs permitidas
    splitter.py     ffprobe/ffmpeg: detectar silêncios, montar segmentos, cortar
    utils.py        checagem de ffmpeg/yt-dlp e formatadores
  cli/       interfaces de linha de comando (argparse)
  api/       servidor FastAPI
    app.py        rotas, execução de jobs em threads, limite de jobs simultâneos
    files.py      navegação/upload/download restritos a downloads/ e separado/
    jobs.py       fila em memória (máx. 50 guardados, 10 ativos)
    schemas.py    validação Pydantic (URL, pastas, prefixo, limite)
    security.py   senha opcional (HTTP Basic), Host permitido, cabeçalhos de segurança
    server.py     ponto de entrada do uvicorn
  web/static/   front-end em HTML, CSS e JS puros (sem build)
  settings.py   preferências em settings.json (escrita atômica)
tests/       pytest
```

## Fluxo de um download

1. A interface chama `POST /api/download`. O schema valida URLs (domínio permitido),
   pasta de saída (dentro de `downloads/` ou `separado/`), itens de playlist e formatos.
2. `JobManager.create` registra o job (429 se já houver 10 ativos).
3. Uma thread espera uma vaga (`HYPERDL_MAX_RUNNING`, padrão 2) e chama
   `downloader.download_urls`, que usa o `yt-dlp` com `FFmpegExtractAudio`.
4. Os callbacks de progresso atualizam o dicionário do job; o front-end consulta
   `GET /api/jobs` a cada segundo.
5. Os caminhos devolvidos são relativos à pasta de dados, sem expor a estrutura do servidor.

## Fluxo de uma separação

1. O áudio vem do upload (`downloads/uploads/`) ou de um arquivo já em `downloads/`/`separado/`.
2. `splitter.split_file` valida limite e prefixo, lê a duração com `ffprobe`, detecta
   silêncios (`silencedetect`) e monta os segmentos em `build_segments`.
3. Cada faixa termina `lead_out` segundos depois do início do silêncio e a seguinte começa
   `lead_in` segundos antes do fim dele. Se as margens somadas passam da duração do
   silêncio, o corte é feito no meio. Silêncios que gerariam faixa menor que `min_track`
   são ignorados e um silêncio no início do arquivo é descartado.
4. Cada faixa é gerada por um `ffmpeg` próprio, com timeout de 300 s.

## Limitações conhecidas

- Os jobs ficam só em memória: reiniciar o servidor apaga o histórico da fila.
- Não há quota de disco; quem tem acesso pode encher o disco com downloads.
- A API não tem usuários: é uma senha única (`HYPERDL_TOKEN`).
- O upload é gravado em modo síncrono dentro da rota assíncrona (aceitável para uso pessoal).
