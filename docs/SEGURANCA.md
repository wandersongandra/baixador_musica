# Segurança

O servidor web executa `yt-dlp` e `ffmpeg` e grava arquivos no disco. Se for exposto a
uma rede, isso precisa de cuidado. Esta página resume o modelo de ameaça e o que foi
corrigido na branch `cursor/melhorias`.

## Problemas encontrados na versão anterior

| Problema | Impacto | Correção |
|---|---|---|
| API sem nenhuma autenticação, com instruções para usar `--host 0.0.0.0` | Qualquer pessoa na rede baixava, enviava e apagava arquivos | `HYPERDL_TOKEN` (HTTP Basic) e recusa de escutar fora do localhost sem token |
| Qualquer URL `http(s)` era aceita e o `yt-dlp` tem extrator genérico | SSRF: o servidor buscava `http://169.254.169.254/` ou serviços internos | Só domínios permitidos (`HYPERDL_ALLOWED_DOMAINS`, padrão YouTube); credenciais na URL e `ytdl:` bloqueados |
| `output_dir` livre nas rotas e em `settings.json` | Gravar arquivos em qualquer pasta que o processo alcance | Pastas resolvidas e restritas a `downloads/` e `separado/` (symlinks incluídos) |
| Navegador de arquivos listava a pasta inteira do projeto | Vazava código, `settings.json` e estrutura | Raiz virtual com só `downloads/` e `separado/` |
| `prefix` sem validação | `../../x` gravava fora da pasta da separação | Só letras, números, `_` e `-` (API e core) |
| `threshold` interpolado no filtro do ffmpeg | Injeção de filtros (`-40dB,amovie=...`) | Só números em dB |
| Arquivo a separar podia ser qualquer arquivo do projeto | Leitura via ffmpeg fora das áreas de conteúdo | Restrito às pastas de conteúdo |
| Sem limite de jobs/URLs/threads | Esgotar CPU, memória e disco | Máx. 50 URLs por pedido, 10 jobs ativos (429), 2 em execução (`HYPERDL_MAX_RUNNING`) |
| Sem cabeçalhos de segurança, sem checagem de `Host` | Clickjacking, DNS rebinding contra servidor local | CSP estrita (sem `unsafe-inline`, fonte local), `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `TrustedHost` |
| Dois atributos HTML montados sem escape no front-end | XSS por nome de pasta/arquivo com aspas | `esc()` aplicado |
| `settings.json` gravado sem atomicidade | Arquivo corrompido se o processo cair | Gravação em arquivo temporário e `os.replace` |

## Pontos fora do código

- Use sempre HTTPS na frente do servidor; HTTP Basic envia a senha a cada requisição.
- Defina `HYPERDL_DATA_DIR` para um volume próprio e com limite de espaço.
- O CLI continua livre (usa o seu usuário). As restrições acima valem para a interface web.
- Dependências: rode `pip-audit` (já está no CI). Mantenha o `yt-dlp` atualizado.
- O CI roda o Gitleaks. Uma busca manual por chaves, tokens e chaves privadas em todo o histórico do git não encontrou segredos.

## Reportar vulnerabilidades

Veja [SECURITY.md](../SECURITY.md).
