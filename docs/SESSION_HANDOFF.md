# SESSION_HANDOFF — 30/11/2026
**Base verificada:** main `17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e`. **Última publicação Pages registrada:** [46426612749](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426612749) SUCCESS, SHA 69a4750bc100; Worker [46426172164](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426172164) SUCCESS no merge #96. Última intervenção de dados: Hunter R37, [consolidação 46426474719](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426474719) SUCCESS, 370 finais / 369 público+renda, zero divergências. Certificação operacional completa não concedida: Hunter/Health smokes falharam.

## Branches e PRs
- main: fonte operacional; reconsultar antes de editar.
- fdg2027/afp-r6-continuous — [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95), draft; CI [46328180479](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46328180479) FAILURE, coleta bloqueada. R5 estática permanece; não afirmar R6 publicada.
- hotfix/r37-hunter-documentary-integrity — [#96](https://github.com/LAERCIOREHEM/formuladogol/pull/96), merged; policy18, cache protegido.
- [#70](https://github.com/LAERCIOREHEM/formuladogol/pull/70) e [#56](https://github.com/LAERCIOREHEM/formuladogol/pull/56), abertas, verificar relevância.
- docs/pmdg-v1 — PMDG-V1 [#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97), MERGED 30/11/2026 (d90647d), CI 46444614057 SUCCESS; main é a referência canônica.

## Próxima ação
P0: em 01/12 BRT retomar AFP-R6 (retomada previamente agendada para 08h; confirmar tarefa externa se necessário); reconciliar main/ledger e R37/finais, testar e só publicar com gates reais. P1: investigar smokes [Hunter](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804632) e [Health](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804401), checar borderô CBF gratuitamente. P2: aplicar PMDG às próximas intervenções. Ver [KNOWN_ISSUES](KNOWN_ISSUES.md).

## Restrições e autorizações
Até 01/12 00h BRT: sem API-Football, inclusive status. Não resetar cotas. R6 autorização anterior condicionada a gates; não ativar 2027 ou AF2. PMDG: merge exclusivamente documental autorizado para #97; deploy e consumo pago não autorizados. Sem reenvio editorial ambíguo. [OPERATIONAL_RULES](OPERATIONAL_RULES.md).

## Testes e referências
[CURRENT_STATE](CURRENT_STATE.md) contém evidências detalhadas e [TESTING](TESTING.md) gates. PMDG: [CI 46439652255](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46439652255) SUCCESS no head anterior; revalidar CI do head final na PR #97. [README](README.md) para navegar. Revalidar todos os dados datados. 

## Checkpoint UX-R8 — 30/11/2026 21h04 BRT
Base main `17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e`; branch `fdg2027/ux-r8-composition`, [PR #99](https://github.com/LAERCIOREHEM/formuladogol/pull/99), estado implementado em branch, CI/release a verificar. Comparador legado omitido de SL02; restaurado 2–3 clubes/seis dimensões/histórico. Prévia B 18/20, A 16/20, sem classificação artificial ou ativação 2027. Próximo: conferir CI, conflitos, GO de publicação e smoke no domínio; preservar AFP-R6 #95 e pausa até 01/12 BRT. PMDG-V1.1 #98 ainda aberta, autorização de merge separada. [Contrato](implementation-contracts/FDG-UX-R8.json).


## UX-R8 — correção da homologação integrada (30/11/2026, BRT)
[CI 46543071613](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46543071613) FAILURE: teste de regressão Data Pulse D exige E3 para todos os resultados finais; E3 versionado cobre 364, resultados 370. O passo de regeneração documental E1/E3/E4 só executava em LIVE-R2. Teste específico UX-R8 (8 combinações de navegador), montagem, integração visual e rollback passaram. Correção na [PR #99](https://github.com/LAERCIOREHEM/formuladogol/pull/99): regeneração offline pelos scripts já usados em produção antes da montagem de **todo candidato habilitado** no workflow SL02, com self-tests E3/E4 e validações E3/E4/Data Pulse. Sem relaxar assertivas, fabricar provas pré-jogo, alterar modelo, dados versionados ou deploy.yml. Próxima ação: confirmar CI do novo head, inclusive restante da regressão antes interrompida; registrar evidência na PR. Sem merge/deploy/API paga nesta intervenção; #95/#98 preservadas.
