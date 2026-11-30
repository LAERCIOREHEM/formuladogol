# AGENTS — protocolo permanente do Fórmula do GOL (PMDG-V1.1 — Continuous Session Persistence)
Escopo: todo o repositório; instruções especializadas podem complementar sem enfraquecer segurança. Leia [índice](docs/README.md), [estado](docs/CURRENT_STATE.md), [handoff](docs/SESSION_HANDOFF.md) e [regras operacionais](docs/OPERATIONAL_RULES.md). O repositório é SSOT; conversas são contexto histórico, não evidência de execução.

## Antes
1. Identificar repo, main/head, PRs, issues, jobs e deployments reais; ler documentação e contratos pertinentes.
2. Checar restrições, autorizações, custos, dependências, riscos e regressões. Não repetir implementação concluída nem assumir que estado histórico continua válido. Conflito/ausência de evidência: registrar e verificar; não inventar.
3. Planejar branch e testes proporcionais; identificar gatilhos indiretos de produção. Não usar secrets ou copiar dados pessoais.

## Durante
1. Preservar funcionalidades, arquitetura e regras esportivas; não regredir FINAL, AF, SEO, PWA, notificações, dados recentes ou temporada 2026.
2. Respeitar [custos e integrações](docs/API_INTEGRATIONS.md), [segurança](docs/SECURITY.md) e autorizações específicas de merge/deploy/publicação. Sem aumento de cota/assinatura, bypass de guard ou execução paga sem necessidade e permissão.
3. Testar proporcionalmente, registrar decisões com evidência. Diferenciar decisão histórica, proposta, fato verificado e não verificável. Não alterar contrato de modelo sem GO.

## Depois
1. Atualizar documentos impactados, CURRENT_STATE, SESSION_HANDOFF e CHANGELOG quando aplicável, além de DECISIONS/KNOWN_ISSUES/ROADMAP se pertinentes. Vincular commits/PRs/workflows e datar evidência. Não inventar SHA futuro: usar PR/branch e complementar após criação.
2. Separar implementado, testado/homologado, merged e publicado/certificado. Registrar falhas/skips, riscos, pendências, próxima ação e restrições.
3. Executar `python3 docs/tools/validate_pmdg.py` e checklist de PR. Automação de dados pode dispensar atualização manual por evento; mudanças humanas de comportamento requerem handoff/estado. CI não substitui revisão humana. Não disparar deploy para documentação.
4. Não declarar conclusão antes dos gates. A aprovação de uma tarefa não é autorização para outras. Ver [TESTING](docs/TESTING.md).

## Persistência contínua de contexto — PMDG-V1.1 (obrigatória)
Qualquer interação pode ser a última da conversa. **Não aguardar encerramento de sessão, solicitação de handoff ou nova conversa.** O checkpoint documental integra a própria entrega, inclusive quando não há alteração de código.

1. Ao concluir cada implementação, hotfix, release, diagnóstico relevante (inclusive somente leitura) ou decisão técnica, atualizar imediatamente os documentos correspondentes, antes de reportar conclusão ao proprietário. Registrar também falhas, bloqueios, autorizações/restrições novas e mudanças relevantes de prioridade assim que conhecidos. Em trabalho longo, salvar checkpoints nos marcos relevantes, sem esperar o resultado integral.
2. Manter `docs/CURRENT_STATE.md` e `docs/SESSION_HANDOFF.md` atualizados a cada checkpoint relevante. Datar a observação (BRT/UTC explícito), identificar base main e estado efetivamente verificado, distinguir fatos históricos de fatos atuais. Não atualizar artificialmente timestamps nem declarar certificação sem evidência.
3. Registrar decisões e justificativas, pendências, dependências, riscos, restrições e autorizações vigentes (escopo, data, condições), testes/CI e resultados, próxima ação concreta e referências verificáveis. Atualizar CHANGELOG, DECISIONS, KNOWN_ISSUES, ROADMAP e documentos especializados quando impactados.
4. Versionar o conhecimento necessário no repositório, no mesmo commit ou conjunto de commits da implementação, em branch autorizada. Para diagnóstico/decisão sem alteração de código, usar checkpoint documental isolado. Não depender de texto no chat, memória privada, arquivo local ou artifact efêmero. Não incluir credenciais ou dados sensíveis.
5. Se não houver autorização de merge, manter checkpoint e alterações na branch de trabalho; identificar branch, base/head SHA verificáveis, PR (número/link quando criado), situação de CI, trabalho não integrado, restrições e próxima ação. Antes de criar a PR, referenciar branch/compare; após criação, registrar o vínculo no próprio registro da PR e consolidar no handoff na próxima atualização documental necessária, obrigatoriamente antes do merge. Não alterar main para contornar autorização; não usar force-push. Se não for possível persistir, declarar explicitamente o bloqueio e o último checkpoint confirmado, sem prometer recuperação de trabalho não versionado.
6. Após CI/merge/deploy autorizado ou mudança de estado significativa, reconciliar o checkpoint com as evidências reais e registrar o novo estado na branch permitida. Agrupar atualizações com a implementação ou próximo commit necessário, evitando commits cosméticos, loops de autocommit e workflows/deploys desnecessários. Quando não houver autorização para escrever na main após integração, usar registro verificável na PR/branch e consolidar no próximo checkpoint autorizado; não deixar uma referência pendente contradizer o estado real.
7. Não criar cron, polling, novas chamadas pagas ou deploy apenas para persistir contexto. A CI documental existente é suficiente para estrutura; revisão factual continua obrigatória. Eventos rotineiros de automação de dados sem decisão/mudança operacional relevante não exigem commit documental por evento; atualizar no próximo checkpoint humano relevante.
8. Ao retomar em outra conversa, ler AGENTS, CURRENT_STATE e SESSION_HANDOFF da main; consultar também PRs/branches abertas e seus checkpoints mais recentes, inclusive trabalho não integrado. Confirmar base, head, CI, estado de produção, restrições e autorizações com o GitHub. Retomar do último checkpoint verificável sem repetir etapas concluídas nem presumir merge/deploy. Se houver divergência, reconciliar evidência antes de agir.

**Critério de conclusão:** nenhuma entrega relevante está completa enquanto a documentação impactada, o estado e o handoff não estiverem persistidos no repositório dentro da autorização vigente, ou o impedimento de persistência estiver explicitamente reportado. Uma CI verde não prova frescor semântico nem substitui essa obrigação.
