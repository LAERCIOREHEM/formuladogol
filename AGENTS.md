# AGENTS — protocolo permanente do Fórmula do GOL (PMDG-V1)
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
