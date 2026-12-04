# Arquitetura
## Fluxo principal
```text
ESPN / CBF / fontes verificadas -> Python e Workers -> validação determinística
 -> JSON versionado main -> build Pages + overlay SL02 -> domínio público
ESPN scoreboard -> LiveState compartilhado no navegador -> projeção provisória
Cloudflare Push/Orchestrator -> FINAL, filas, alertas, D1/DO, health -> Actions
Hunter (enriquecimento independente) -> evidência por campo -> reconciliação Pages/D1
```
- GitHub Pages: HTML, CSS, JS sem framework; PWA via [manifest](../manifest.webmanifest) e [service worker](../sw.js). Rotas e assets em [DOCUMENTACAO](DOCUMENTACAO.md) (baseline). Overlay em [SL02](../research/fdg2027/sl02-release/README.md); montagem, hashes, SEO, rollback visual preservando JSONs recentes.
- Coleta Python: [atualizar_espn.py](../atualizar_espn.py), [workflow](../.github/workflows/atualizar-brasileirao.yml), dados [resultados](../resultados.json), [jogos](../jogos.json), [tabela](../tabela.json), diretório dados-br; validação antes de publicar. [Deploy](../.github/workflows/deploy.yml) main-only.
- Workers Cloudflare: [orchestrator](../cloudflare/orchestrator-worker/wrangler.template.jsonc) e [push](../cloudflare/push-worker/wrangler.template.jsonc); configuração efetiva deriva de contratos e secrets, não de README. [Contratos](operations/CONTRACTS.md), [migração](ORQUESTRADOR-CLOUDFLARE-MIGRACAO.md), [notificações](NOTIFICACOES_OPERACAO.md). Supabase para feedback/legado, não autoridade do AF; [SQL legado](../supabase/brasileirao_apostas.sql).
- RAG/MCP operacional: BM25 local, gateway read-only, falha não bloqueia futebol; [runbook](operations/runbooks/OPS-INTELLIGENCE-RAG-MCP.md). IA não é fonte esportiva.
- Pesquisa 2027 e adaptadores públicos segregados em research/fdg2027; [E12](../research/fdg2027/e12/README.md). Branch AFP-R6 não está em main na data-base.
