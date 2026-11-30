# SESSION_HANDOFF — 30/11/2026
**Base verificada:** main `17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e` (30/11/2026, 18h16 BRT). **Última publicação Pages registrada:** [46426612749](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426612749) SUCCESS, SHA 69a4750bc100; Worker [46426172164](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426172164) SUCCESS no merge #96. Última intervenção de dados: Hunter R37, [consolidação 46426474719](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426474719) SUCCESS, 370 finais / 369 público+renda, zero divergências. Certificação operacional completa não concedida: Hunter/Health smokes falharam. Último workflow observado: [Elencos ESPN 46491331281](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46491331281) SUCCESS, atualização rotineira dos dois JSONs de elencos.

## Branches e PRs
- main: fonte operacional; reconsultar antes de editar.
- fdg2027/afp-r6-continuous — [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95), draft; CI [46328180479](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46328180479) FAILURE, coleta bloqueada. R5 estática permanece; não afirmar R6 publicada.
- hotfix/r37-hunter-documentary-integrity — [#96](https://github.com/LAERCIOREHEM/formuladogol/pull/96), merged; policy18, cache protegido.
- [#70](https://github.com/LAERCIOREHEM/formuladogol/pull/70) e [#56](https://github.com/LAERCIOREHEM/formuladogol/pull/56), abertas, verificar relevância.
- PMDG-V1 [#97](https://github.com/LAERCIOREHEM/formuladogol/pull/97) MERGED (d90647d), CI definitiva [46444614057](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46444614057) SUCCESS; main é referência canônica.
- `docs/pmdg-v1-1-continuous-persistence` — PMDG-V1.1, [PR da branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Adocs%2Fpmdg-v1-1-continuous-persistence), base `17b7c40f0e332c746d51ac4f2d67bc1ae5d9035e`; alterações documentais não integradas à main, consultar head e CI na PR. Aguardando autorização específica de merge; sem deploy. Checkpoint contém a nova regra de persistência e as evidências da sessão, sem depender do chat.

## Próxima ação
P0: em 01/12 BRT retomar AFP-R6 (retomada previamente agendada para 08h; confirmar tarefa externa se necessário); reconciliar main/ledger e R37/finais, testar e só publicar com gates reais. P1: investigar smokes [Hunter](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804632) e [Health](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804401), checar borderô CBF gratuitamente. P2: revisar a PR PMDG-V1.1 e integrar somente após autorização e CI; aplicar persistência contínua a cada checkpoint relevante. Ver [KNOWN_ISSUES](KNOWN_ISSUES.md).

## Restrições e autorizações
Até 01/12 00h BRT: sem API-Football, inclusive status. Não resetar cotas. R6 autorização anterior condicionada a gates; não ativar 2027 ou AF2. PMDG-V1 #97 integrada; V1.1 autorizada para implementação documental em branch, sem autorização de merge nesta intervenção; deploy e consumo pago não autorizados. Sem reenvio editorial ambíguo. [OPERATIONAL_RULES](OPERATIONAL_RULES.md).

## Testes e referências
[CURRENT_STATE](CURRENT_STATE.md) contém evidências detalhadas e [TESTING](TESTING.md) gates. PMDG-V1: [CI 46444614057](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46444614057) SUCCESS; PMDG-V1.1: consultar CI do head final na [PR da branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Adocs%2Fpmdg-v1-1-continuous-persistence); não presumir sucesso. A persistência deve ser feita por checkpoint, inclusive em diagnóstico e decisão sem código, antes de concluir a interação. [README](README.md) para navegar. Revalidar todos os dados datados. 
