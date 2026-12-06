# Publicar na Cloudflare: o que dá e o que não dá

Resumo: o **front-end** roda de graça na Cloudflare. O **back-end** (yt-dlp + FFmpeg)
**não roda** no plano gratuito, nem em Workers JavaScript, nem em Workers Python.
Valores e limites abaixo vêm da documentação oficial da Cloudflare consultada em
06/12/2026; confira antes de contratar, pois mudam.

## Por que o back-end não cabe no Workers

- Workers (JavaScript) e Python Workers rodam em isolates/WebAssembly (Pyodide). Não existe
  processo para criar: `subprocess`, `multiprocessing` e execução de binários (`ffmpeg`,
  `ffprobe`) não funcionam. O `yt-dlp` precisa do `ffmpeg` para converter para MP3 e para
  cortar as faixas.
- O plano gratuito limita o tempo de CPU a 10 ms por requisição; o plano pago permite
  até 5 minutos. Converter e separar áudio leva muito mais que isso.
- O sistema de arquivos do Python Workers é só memória e some quando o isolate termina.
  Downloads grandes teriam que ir para o R2.
- Mesmo reescrevendo tudo, o YouTube costuma bloquear IPs de datacenter (inclusive da
  Cloudflare) com "Sign in to confirm you're not a bot". Rodar em casa tende a funcionar melhor.

## Opções

### A. Tudo na Cloudflare, de graça: não é viável

Só seria possível se o servidor apenas devolvesse ao navegador os links diretos de mídia do
YouTube. Isso perde conversão (MP3), metadados, capa e separação de faixas, quebra com
frequência e agrava o risco de violar os termos do YouTube. **Não recomendado.**

### B. Front-end na Cloudflare (grátis) + back-end na sua própria máquina (grátis)

- Front-end: Workers com Static Assets. Requisições a arquivos estáticos são gratuitas e
  ilimitadas e não há custo de armazenamento.
- Back-end: o programa atual, rodando no seu PC, num mini PC/Raspberry Pi ou numa VM
  gratuita de outro provedor, exposto com **Cloudflare Tunnel** (sem abrir portas no roteador).
- Acesso: **Cloudflare Access** (plano Zero Trust gratuito, até 50 usuários) com login por
  e-mail, mais `HYPERDL_TOKEN` como segunda camada.
- Custo: US$ 0. A máquina precisa ficar ligada. Rodar na sua rede residencial ajuda contra
  o bloqueio de bots do YouTube.

Desenho recomendado: um Worker no seu domínio serve o front-end e encaminha `/api/*` para o
túnel. Assim front e API ficam na mesma origem, sem CORS, e o Access protege tudo de uma vez.

### C. Cloudflare Containers (tudo na Cloudflare, pago)

Containers rodam uma imagem Docker (Python + FFmpeg) atrás de um Worker. Exige o plano
**Workers Paid**.

| Item | Valor |
|---|---|
| Plano Workers Paid | US$ 5 por mês (mínimo da conta) |
| Memória | 25 GiB-hora/mês incluídas, depois US$ 0,0000025 por GiB-segundo |
| CPU | 375 vCPU-minutos/mês incluídos, depois US$ 0,000020 por vCPU-segundo |
| Disco | 200 GB-hora/mês incluídos, depois US$ 0,00000007 por GB-segundo |
| Saída de rede (América do Norte e Europa) | 1 TB/mês incluído, depois US$ 0,025 por GB |
| Instâncias | de `lite` (1/16 vCPU, 256 MiB, 2 GB) a `standard-4` (4 vCPU, 12 GiB, 20 GB) |

Cobra-se enquanto o contêiner está ativo (de 10 em 10 ms) e ele "dorme" sozinho. Para uso
pessoal, o custo tende a ficar perto dos US$ 5 fixos. O disco do contêiner é efêmero: os
arquivos precisam ir para o R2 (ou ser baixados na hora). O bloqueio de IP de datacenter
do YouTube continua valendo. Existe a opção de um limite de gastos (spending limit) no Workers.

## Recomendação

Opção **B**: custo zero, preserva todas as funções e evita o bloqueio de IP. A opção **C**
só vale se você precisa que funcione com o seu computador desligado e aceita o custo e o
risco de bloqueio pelo YouTube.

## O que fazer depois da decisão

Nada foi criado na Cloudflare até agora (sem recursos, DNS, tokens ou deploys). Para a opção B:

1. Rodar o back-end com `HYPERDL_TOKEN` e `HYPERDL_DATA_DIR` definidos, escutando em `127.0.0.1`.
2. Criar o Tunnel apontando para `http://127.0.0.1:8000` e uma aplicação no Access.
3. Publicar o Worker com os arquivos de `hyperdl/web/static/` como Static Assets e a rota
   `/api/*` encaminhada ao túnel.

## Aviso legal

Baixar músicas do YouTube, Spotify e similares normalmente viola os Termos de Serviço
dessas plataformas e pode violar leis de direitos autorais. Hospedar publicamente um
serviço assim aumenta a exposição (você passa a ser o operador). Mantenha o acesso
privado e restrito a conteúdo que você pode legalmente copiar. Isto não é aconselhamento
jurídico.
