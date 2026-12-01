# Registro de decisões (ADR leve)
Cada nova entrada: ID/data, contexto, decisão, alternativas, justificativa, consequências, evidência, status e condição de revisão. Não atribuir aprovação não comprovada.

| ID | Decisão / justificativa | Alternativa rejeitada ou adiada | Evidência/status |
|---|---|---|---|
| ADR-001 | Dados e regras determinísticas como autoridade; snapshots íntegros | IA como fonte ou sobrescrever por parcial | [contratos](operations/CONTRACTS.md), vigente |
| ADR-002 | FINAL dispara backend; live provisório no browser | pipeline pesado por gol | [LIVE-R2](implementation-contracts/FDG-LIVE-R2.json), merge #94; teste runtime separado |
| ADR-003 | AF1.3 incumbent, AF2 shadow | promoção por backtest retrospectivo | [E12](../research/fdg2027/e12/README.md), NO-GO |
| ADR-004 | AF-Player nota única, AF-Squad ponderado por minutos, AF-Score independente | percentil como nota e extremos forçados | [R5](../research/fdg2027/sl02-release/AFP-R5.md), merge #88 |
| ADR-005 | Cost Shield conserva núcleo esportivo em qualquer modo | corte global por billing atrasado | [R2](CF-COST-SHIELD-R2.md) |
| ADR-006 | Reserva durável antes de envio editorial | retry SMTP ambíguo | [R36](FDG-EDITORIAL-MAIL-R36.md) |
| ADR-007 | Quarentena de fonte pré-jogo de outro confronto; espaçamento pago | retries repetitivos e números de outra partida | [#96](https://github.com/LAERCIOREHEM/formuladogol/pull/96), merge; smokes pendentes |
| ADR-008 | Atualização AFP pós-FINAL, ledger 80/24h, pausa 30/11 | reset artificial ou bypass | [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95), em desenvolvimento |
| ADR-009 | PMDG: índice canônico, documentação datada, CI offline de PR | substituir acervo/RAG ou agendar scraping | [#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97), merge documental autorizado 30/11/2026; verificar integração efetiva |

| ADR-R8 | Recuperar o comparativo original 2–3 clubes e exibir composição preliminar por provas estruturais, sem ativar temporada | Recalcular AF ou utilizar 0/100 arredondado; atribuir posições fictícias | [Contrato R8](implementation-contracts/FDG-UX-R8.json), branch isolada; verificar CI/merge |


## UX-R8-HF1 — certificação pública (30/11/2026, 21h44 BRT)
PR #99 MERGED em 321b4f1; [CI SL02 46544934868](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46544934868) e PMDG 46544934869 SUCCESS, 370 finais auditados, 188 previsões comprovadas; [deploy 46546811794](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46546811794) job Pages SUCCESS, navegador público FAILURE na linha 186: assertiva histórica "2027 · Em breve", substituída intencionalmente por link "2027 · Clubes confirmados". Hotfix em `hotfix/ux-r8-public-smoke`, [PR da branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Ahotfix%2Fux-r8-public-smoke), atualiza contrato compartilhado de link no teste local e público, acrescenta verificação funcional das duas composições e retorno 2026, comparação AF-Score (3 clubes, 18 notas e histórico), preservando todos os testes anteriores e guards. Reutiliza workflow SL02 com job restrito de leitura do domínio já publicado, sem repetir deploy, sem alterar frontend/dados/algoritmos, sem API paga. Próxima ação: CI documental e smoke público da PR; integração apenas autorizada. #98 em conflito documental, #95 independente e pausa API-Football mantida. Não considerar certificação pública concluída antes de evidência.


## FDG-UX-R9 — checkpoint 30/11/2026 22h25 BRT
Base main `b9acf7d109f3ec17ca79fe57592e70ddb9584011`, branch `fdg2027/ux-r9-objective-intelligence`, [PR da branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Afdg2027%2Fux-r9-objective-intelligence). #99 e #100 MERGED, R8 smoke 46548065096 SUCCESS; #101 correção documental Botafogo–Bahia aberta, não absorver nem publicar implicitamente; #95 AFP-R6 retomada em 01/12 BRT; #98 PMDG-V1.1 conflito documental. R9 recupera painel de metas na classificação e matriz de patamares nas probabilidades, usando JSON existente com 11 níveis/2M e hash comum. Distingue prova matemática, patamar e possibilidade aritmética; mantém pontuação consolidada, sem ativar 2027. Inventário estático de paridade em [UX-R9](../research/fdg2027/sl02-release/UX-R9.md), lacunas candidatas não restauradas sem escopo. Testes compartilhados com smoke público; CI integrada e aprovação de merge/publicação pendentes. Sem consultas pagas, sem alterar dados/motores. Próxima ação: confirmar CI e autorizações; verificar publicação no domínio e atualizar checkpoint.
