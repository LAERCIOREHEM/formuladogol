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
| ADR-009 | PMDG: índice canônico, documentação datada, CI offline de PR | substituir acervo/RAG ou agendar scraping | [#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97), MERGED 30/11/2026 (d90647d) |
| ADR-010 | PMDG-V1.1: persistência contínua por marco relevante, inclusive diagnóstico/decisão sem código, com estado, handoff e evidência versionados antes da conclusão | esperar encerramento do chat; guardar apenas na memória da IA; criar jobs recorrentes para documentação | Solicitação do proprietário 30/11/2026 18h16 BRT; [branch/PR](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Adocs%2Fpmdg-v1-1-continuous-persistence), pendente de integração; sem alteração de produto. Revisar se houver conflito entre checkpoint e autorização. |
