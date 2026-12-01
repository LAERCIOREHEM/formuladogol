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


## SC-R3 — Historical Archive & Museum (01/12/2026 BRT)
Autorização específica etapas 09–10, base b4af0591f4dec06f9c001041ef7610bfa322f88c. SC-R2 ARMED e job auxiliar SL02 143056241875 SUCCESS posteriormente confirmado; PR95 draft independente. Candidato branch fdg2027/sc-2026-r3: acervo /acervo/2026/serie-a/ e manifesto com divisão/temporada, oito hashes e refs Git, seis arquivos públicos; revisões factuais content-addressed recuperadas de commits first-parent da prova CBF, campanha 38 jogos, classificação/380 resultados e agenda, recordes com empates preservados. Sem duplicar bases brutas; referências rankings/R5 parcial, artilharia apenas se ledger integral reconciliado, SC-R2 por revisão/hash de artefato e links certificados; complementos não bloqueiam fatos. Museum preserva história/título já reconhecido, adiciona estado e link; campanha final exige 380 FINAL+CBF persistidos. Revisões anteriores preservadas se correção aguardando prova. Pages stage após SC-R2, verificação HTTP de bytes antes de entrega, sem cron/Worker/consulta paga/previsão. CI real em worktree descartável: pré-final, prova ausente/adulterada/não persistida, 380 sintético e correção versionada, rebuild limpo, hashes; navegador 10 combinações/30 capturas. Estado CANDIDATE, ainda sem aprovação de gates ou deploy; não ativar 2027/AF2, SC-R4/5. Após aprovação integral merge/deploy SC-R3 já autorizado; certificar domínio e registrar PMDG. Limite: referências científicas/rankings e complementos refletem edição SC-R2 e fontes versionadas; não constituem redistribuição de bases brutas nem certificação de AFP-R6. Fechamento definitivo ainda futuro.
