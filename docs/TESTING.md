# Testes e certificação
## Gates por impacto
1. Inspeção de diff/escopo e autorização; unidade offline e regressões de incidentes; não rodar coleta externa sem necessidade.
2. Contratos de dados: identidade, partição 380, monotonicidade FINAL, hashes AF e 2 milhões; [contratos](operations/CONTRACTS.md), [integridade](operations/runbooks/SPORTING-INTEGRITY.md).
3. Frontend: browser real desktop/mobile, temas, navegação/masthead único, tabelas e scroll, PWA, fontes de mídia, Data Pulse, hashes e SEO; [SL02](../research/fdg2027/sl02-release/README.md). Mock não certifica rede/SMTP/Push.
4. Worker: regressões de Hunter, factual, cost shield e low-latency; smoke real somente autorizado e com orçamento. Revisar jobs por SHA, distinguir skipped/cancelled/failure.
5. Publicação autorizada: conferir domínio, artefato/hash e timestamps; registrar CI e runtime separados. Não fazer merge/deploy quando gate obrigatório falha.

## PMDG
`python3 docs/tools/validate_pmdg.py` (stdlib, offline). Verifica presença dos arquivos, links relativos no conjunto canônico, referências obrigatórias de handoff, atualização documental para PRs com mudança humana de código (modo --base, exclui dados/artefatos gerados e automação puramente documental; revisão humana decide exceções), e testes internos do validador. CI somente PR, sem secrets, APIs, cron ou deploy; não verifica verdade de links remotos, frescor real ou conteúdo semântico. A revisão humana compara evidência e status; não transformar checklist em falsa certificação.

## Evidência inicial
[CURRENT_STATE](CURRENT_STATE.md): Pages SUCCESS, reconciliação SUCCESS, dois smokes FAILURE, AFP-R6 FAILURE. PMDG não reroda esses jobs.

## PMDG-V1.1 — aceitação de checkpoint
Antes de reportar conclusão de um marco relevante, revisar a atualização de CURRENT_STATE e SESSION_HANDOFF, documentos impactados, evidências e estado distinto de main/branch/produção. Para diagnósticos sem código, a exigência documental é a mesma; o validador offline verifica estrutura e parte do diff, não detecta conversas ou decisões não registradas. Usar a CI existente, sem cron ou novo workflow; sem aprovar merge só por checklist. Registrar bloqueio se persistência não for possível.
