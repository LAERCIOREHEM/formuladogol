# Pendências — 30/11/2026
| ID | Prioridade | Evidência e próximo passo |
|---|---|---|
| K01 | P0 | AFP-R6 [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95) draft; [CI](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46328180479) falhou por quota; aguardar 01/12 BRT, reconciliar main e recuperar R37/finais, sem bypass |
| K02 | P1 | Botafogo 1x2 Bahia, 28/11, CBF 362/832252, ESPN 401841336: público/renda ausentes; 32.903/30.347 eram Barcelona-EQU; 19.121/R$1.100.400 pertencem Copa do Brasil 2024. [Evidência PR96](https://github.com/LAERCIOREHEM/formuladogol/pull/96#issuecomment-7280052214); [borderô](https://conteudo.cbf.com.br/sumulas/2026/142362b.pdf) 404 em verificação anterior, [relatório](https://conteudo.cbf.com.br/sumulas/2026/142362rdj.pdf) sem números. Consultar fonte gratuita, manter nulos |
| K03 | P1 | [Hunter smoke](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804632) falha em expectativa R37-HF2 apesar de policy18; não reduzir checks sem validar contrato |
| K04 | P1 | [Health smoke](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46426804401) falhou; identificar causa com logs e telemetria read-only; não declarar saúde verde |
| K05 | P2 | PR [#70](https://github.com/LAERCIOREHEM/formuladogol/pull/70) e [#56](https://github.com/LAERCIOREHEM/formuladogol/pull/56) abertas; verificar relevância frente à main antes de fechar/mesclar |
| K06 | P2 | Contrato LIVE-R2 e README SL02 contêm status de prévia histórico; release-mode e merge mais recentes prevalecem para fatos; não alterar contratos de produção nesta PR |
| K07 | P2 | E12 NO-GO, artifacts com retenção finita, direitos/rollback distribuído/prospectivo não certificados; [E12](../research/fdg2027/e12/README.md) |
| K08 | P2 | Histórico integral de conversas e todos os 96 diffs não recuperados; referências documentais são índice, não certificação de todas as versões |

Encerrar somente com evidência de correção, CI e runtime quando aplicável. Não confundir ausência de fonte com erro de cálculo.

- K-R8: comparativo AF-Score omitido na interface SL02 apesar de existir no legado. Correção preparada na [branch/PR R8](https://github.com/LAERCIOREHEM/formuladogol/pull/99); pendente homologação e publicação. Prévia A/B não equivale a composição homologada pela CBF.


## UX-R8 — correção da homologação integrada (30/11/2026, BRT)
[CI 46543071613](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/46543071613) FAILURE: teste de regressão Data Pulse D exige E3 para todos os resultados finais; E3 versionado cobre 364, resultados 370. O passo de regeneração documental E1/E3/E4 só executava em LIVE-R2. Teste específico UX-R8 (8 combinações de navegador), montagem, integração visual e rollback passaram. Correção na [PR #99](https://github.com/LAERCIOREHEM/formuladogol/pull/99): regeneração offline pelos scripts já usados em produção antes da montagem de **todo candidato habilitado** no workflow SL02, com self-tests E3/E4 e validações E3/E4/Data Pulse. Sem relaxar assertivas, fabricar provas pré-jogo, alterar modelo, dados versionados ou deploy.yml. Próxima ação: confirmar CI do novo head, inclusive restante da regressão antes interrompida; registrar evidência na PR. Sem merge/deploy/API paga nesta intervenção; #95/#98 preservadas.
