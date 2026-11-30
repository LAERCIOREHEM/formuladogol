# Runbook de continuidade
## Antes de modificar
Leia [handoff](SESSION_HANDOFF.md), [estado](CURRENT_STATE.md), [regras](OPERATIONAL_RULES.md) e o contrato específico. Consulte head da main, PR/CI, logs e deployments por SHA; faça diff e identifique efeitos de gatilhos. Se informação divergir, preserve dados e documente, não presuma execução.

## Pós-FINAL / dados
1. Compare ESPN FINAL, resultados, tabela, AF e manifesto por identidade e timestamps. Use [integridade esportiva](operations/runbooks/SPORTING-INTEGRITY.md). Não reexecute cálculo por gol; use último snapshot consistente quando fonte falha.
2. Enriquecimento isolado: [integridade factual](operations/runbooks/POSTGAME-FACTUAL-INTEGRITY.md) e [elegibilidade](operations/runbooks/POSTGAME-COMPETITION-ELIGIBILITY.md). Compare Pages/D1 e correções curadas, quarentena por campo e cache. Para 401841336: primeiro PDF oficial do borderô, conferir jogo 362 e campos; sem fonte, deixar nulo, sem retry pago excessivo.
3. AFP: seguir [#95](https://github.com/LAERCIOREHEM/formuladogol/pull/95) e pausa vigente; checar ledger antes de qualquer chamada autorizada. Candidato real, teste browser, merge/deploy condicionado; preservar R5, publicar ambos atomicamente e verificar gatilho por FINAL.

## Falha de deploy/health
Localizar primeiro step que falhou, SHA, fonte, janela e guarda; distinguir dados de alteração estrutural. Não remover validação global. Rollback visual via release-mode e rebuild atual (não restaurar ZIP antigo). [SL02](../research/fdg2027/sl02-release/README.md), [rollback R10R16](operations/R10R16-ROLLBACK.md). Billing indisponível: core continua, cotas atômicas para opcional ([R2](CF-COST-SHIELD-R2.md)).

## Alertas
[Sincronização autor de gol](operations/runbooks/LIVE-GOAL-SCORER-SYNC.md), [notificações](NOTIFICACOES_OPERACAO.md), [entrega editorial](FDG-EDITORIAL-MAIL-R36.md): investigar claim e log SMTP antes de qualquer reenvio; não reenviar R36. [RAG/MCP](operations/runbooks/OPS-INTELLIGENCE-RAG-MCP.md) para diagnóstico sem escrita.

## Checkpoint contínuo (não depende do encerramento)
A cada implementação, hotfix, release, diagnóstico relevante ou decisão, registre imediatamente SHA/base, branch, PR, CI, publicação (se houver), evidência, riscos, autorizações/restrições e próxima ação; atualize CURRENT_STATE, SESSION_HANDOFF e documentos impactados conforme [AGENTS](../AGENTS.md). Persista na branch permitida, antes da resposta conclusiva; não aguarde encerramento. Ao retomar, leia também os checkpoints de branches/PRs não integradas. Não invente SHA futuro, nem confunda estado em branch com produção. Nunca iniciar execução de produção apenas para atualizar docs.
