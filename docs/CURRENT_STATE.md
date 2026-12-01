# Estado verificado — 30/11/2026 (BRT)
Base main verificada 30/11/2026 BRT: [17b7c40f0e33](https://github.com/LAERCIOREHEM/formuladogol/commit/17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e); snapshot esportivo anterior permanece referenciado por seu próprio SHA. Revalidar antes de atuar.

| Componente | Evidência / situação |
|---|---|
| Pages | [46426612749](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426612749) SUCCESS no SHA 69a4750bc100 (10h15 BRT); não implica todos os smokes verdes |
| Worker Push | [46426172164](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426172164) SUCCESS no merge da PR96; log Hunter posterior reporta policy 18 |
| UI SL02 | [release-mode](../research/fdg2027/sl02-release/release-mode.json): sl02, season 2026 |
| AF-Previsão | 1.3 vigente segundo [E12](../research/fdg2027/e12/README.md); 2.0 shadow, NO-GO |
| AF-Player / AF-Squad | R5 integrada [#88](https://github.com/LAERCIOREHEM/formuladogol/pull/88); base R4.1 aprovada: 740 atletas, 363 catalogados, 346 detalhados, 28/11; R5: 738 notas. Não afirmar atualização integral da R37 |
| AFP-R6 | [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95) draft aberto, head 02c3488e90d3954b583a49661a2cccdc6e43603d; [CI 46328180479](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46328180479) falhou por cota interna / ausência de candidato, não homologado |
| LIVE-R2 | [#94](https://github.com/LAERCIOREHEM/formuladogol/pull/94) merge em 29/11; contrato histórico ainda diz pending; evidência de merge não altera status do contrato automaticamente |
| Hunter R37 | [#96](https://github.com/LAERCIOREHEM/formuladogol/pull/96) merge 3e51a8b5a3ce99b40133bab7715adf196d48e4b3, correção cache 591423a2f92e6bf10249f9f13a55106c80c37b23; [consolidação](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426474719) SUCCESS |
| Público/renda | [auditoria](../dados-br/auditoria-reconciliacao-publicos.json): 370 finais; 369 com público, 369 com renda, 9.229.545 presentes, zero divergências; único pendente 401841336 |
| Smokes | [Hunter 46426804632](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804632) FAILURE (expectativa R37-HF2 antiga, policy18 observada; eventos amostrados PASS); [Health 46426804401](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804401) FAILURE, causa específica não comprovada. [R33](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804411) e [Readiness](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804309) SUCCESS |
| Outras PRs abertas | [#70](https://github.com/LAERCIOREHEM/formuladogol/pull/70) preview SL02; [#56](https://github.com/LAERCIOREHEM/formuladogol/pull/56) prova Cost Shield R1. Reavaliar obsolescência; não fechar automaticamente |

Não foi consultado runtime diretamente nesta auditoria; resultados são metadados/logs GitHub e arquivos versionados. Cotas/billing atuais não inferíveis. [Pendências](KNOWN_ISSUES.md), [handoff](SESSION_HANDOFF.md).

## PMDG-V1 — governança documental
[#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97): CI inicial [46439652255](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46439652255) SUCCESS; merge exclusivamente documental autorizado em 30/11 às 11h55 BRT. Estado final verificável pela PR e pela presença dos arquivos na main. Não confundir SHA documental com SHA publicado; nenhum deploy solicitado.

## FDG-UX-R8 — checkpoint 30/11/2026 21h04 BRT
Branch `fdg2027/ux-r8-composition`, [PR #99](https://github.com/LAERCIOREHEM/formuladogol/pull/99), não integrada. Recuperação do comparativo original 2–3 clubes na interface SL02 e prévia 2027 isolada. CBF B/C verificada; AF R37: 12 permanências e 2 quedas certificadas, A 16/20, B 18/20. Não confundir zero simulado com impossibilidade estrutural. Sem alteração de motores/temporada, sem API-Football. CI e publicação pendentes; consultar PR. PMDG-V1 #97 integrada (d90647d); V1.1 #98 permanece separada, não mesclar implicitamente. Última atualização automática de elencos [46491331281](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46491331281) SUCCESS. [Contrato R8](implementation-contracts/FDG-UX-R8.json).


## UX-R8 — correção da homologação integrada (30/11/2026, BRT)
[CI 46543071613](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46543071613) FAILURE: teste de regressão Data Pulse D exige E3 para todos os resultados finais; E3 versionado cobre 364, resultados 370. O passo de regeneração documental E1/E3/E4 só executava em LIVE-R2. Teste específico UX-R8 (8 combinações de navegador), montagem, integração visual e rollback passaram. Correção na [PR #99](https://github.com/LAERCIOREHEM/formuladogol/pull/99): regeneração offline pelos scripts já usados em produção antes da montagem de **todo candidato habilitado** no workflow SL02, com self-tests E3/E4 e validações E3/E4/Data Pulse. Sem relaxar assertivas, fabricar provas pré-jogo, alterar modelo, dados versionados ou deploy.yml. Próxima ação: confirmar CI do novo head, inclusive restante da regressão antes interrompida; registrar evidência na PR. Sem merge/deploy/API paga nesta intervenção; #95/#98 preservadas.
