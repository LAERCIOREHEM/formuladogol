# Estado verificado — 30/11/2026 (BRT)
Base main verificada neste checkpoint (30/11/2026, 18h16 BRT): [17b7c40f0e33](https://github.com/LAERCIOREHEM/formuladogol/commit/17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e). Snapshot datado; revalidar antes de atuar. SHA da publicação esportiva pode ser diferente do SHA da main.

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
[#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97) MERGED em 30/11/2026 às 11h57min53s BRT, commit [d90647d](https://github.com/LAERCIOREHEM/formuladogol/commit/d90647dad1e601898cf0e90ba543ad2a3dfe36b0); [CI definitiva 46444614057](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46444614057) SUCCESS. Após o merge, main avançou por atualização de elencos ESPN: [46491331281](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46491331281) SUCCESS, diff entre d90647d e 17b7c40f0e33 limitado a dados-br/elencos.json e dados-br/auditoria-elencos.json. Sem novo deploy Pages/Worker nos runs recentes consultados. Auditoria público/renda permanece 370/369/369, zero divergências e evento 401841336 pendente.

## PMDG-V1.1 — Continuous Session Persistence
Solicitada em 30/11/2026 às 18h16 BRT. Branch `docs/pmdg-v1-1-continuous-persistence`, [PR vinculada à branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Adocs%2Fpmdg-v1-1-continuous-persistence). Atualização exclusivamente documental, estende PMDG-V1 com checkpoint obrigatório por entrega/diagnóstico/decisão, inclusive trabalho não integrado. Situação: alteração preparada em branch; merge não autorizado nesta intervenção, CI e head final consultáveis na PR. Sem alterações de código de produção, workflows ou dados; sem dispatch de produção ou API paga. A autorização anterior da #97 não se estende à V1.1.
