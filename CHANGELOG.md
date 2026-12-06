# Changelog

## [Não lançado] - branch `cursor/melhorias`

### Corrigido
- Os dois CLIs travavam ao abrir com `NameError: __version__` (`print_banner`).
- Separação de faixas: um silêncio curto podia gerar o mesmo número de faixa duas vezes
  (a segunda sobrescrevia a primeira) e cada faixa "vazava" 0,15 s no início da seguinte.
  Silêncio no início do arquivo agora é descartado.
- Timeout do `ffmpeg` ao cortar faixa não derruba mais o processo inteiro.
- Interface: formato de áudio aparecia como `aac` (corrida entre carregar listas e
  preferências); listas de formatos e qualidades agora têm ordem lógica; erros de
  validação (422) aparecem em texto legível; textos com acentuação correta.

### Interface (redesenho)
- Visual sóbrio e legível: tema claro por padrão e escuro automático, uma única cor de
  destaque, sem gradientes, brilhos, desfoque nem fundo animado. Fonte Inter embutida
  em `static/fonts.css` (licença OFL em `static/fonts/`), sem chamadas ao Google Fonts.
- Mobile primeiro (390 px): campos de 16 px (sem zoom no iOS), alvos de toque de 42 a 46 px,
  tabela de arquivos sem rolagem horizontal.
- Acessibilidade: contraste revisado, foco visível, `aria-pressed` no seletor de modo,
  barra de progresso com `role="progressbar"`, estados em texto (não só cor).
- Micro-interações mantidas e com propósito: troca de abas, avanço animado das barras de
  progresso, pulso nos itens em andamento, avisos que deslizam, botões com resposta ao toque.
- Corrigido `TypeError: Assignment to constant variable` ao criar o cartão de um processo novo.
- CSP estrita: sem `unsafe-inline` (larguras das barras via CSSOM, sem `style=` inline).

### Segurança
- Veja [docs/SEGURANCA.md](docs/SEGURANCA.md): senha opcional, lista de domínios (anti-SSRF),
  pastas restritas, validação de prefixo/limite, limites de jobs, cabeçalhos e Host.

### Adicionado
- Variáveis `HYPERDL_TOKEN`, `HYPERDL_DATA_DIR`, `HYPERDL_ALLOWED_DOMAINS`,
  `HYPERDL_ALLOWED_HOSTS`, `HYPERDL_MAX_RUNNING`.
- Testes: 69 (antes 15), incluindo segurança, segmentação e CLI.
- `ruff` no CI, `requirements.txt` com versões fixadas e `requirements-dev.txt`.
- Documentação em `docs/`.
