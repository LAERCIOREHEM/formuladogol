# PMDG-V1.1 — índice canônico
Snapshot inicial: 30/11/2026, main `69a4750bc1000b9b31df56fa2454919b962b7fef`. Este índice organiza, não substitui, contratos específicos e evidência executável. Estado é datado, não telemetria em tempo real.

| Documento | Responsabilidade |
|---|---|
| [PROJECT_CONTEXT](PROJECT_CONTEXT.md) | identidade e escopo |
| [CURRENT_STATE](CURRENT_STATE.md) | última verificação e evidência |
| [ARCHITECTURE](ARCHITECTURE.md) | componentes e fluxos |
| [BUSINESS_RULES](BUSINESS_RULES.md) | invariantes esportivos e UX |
| [DECISIONS](DECISIONS.md) | decisões e justificativas |
| [CHANGELOG](CHANGELOG.md) | índice histórico de PRs |
| [ROADMAP](ROADMAP.md) | planejamento e gates |
| [OPERATIONAL_RULES](OPERATIONAL_RULES.md) | autorizações e custos |
| [API_INTEGRATIONS](API_INTEGRATIONS.md) | fontes e limites |
| [KNOWN_ISSUES](KNOWN_ISSUES.md) | pendências |
| [TESTING](TESTING.md) | homologação |
| [SECURITY](SECURITY.md) | segurança |
| [RUNBOOK](RUNBOOK.md) | procedimentos |
| [SESSION_HANDOFF](SESSION_HANDOFF.md) | continuidade |

## Autoridade e precedência
1. Instrução explícita vigente do proprietário e contratos de segurança; conflito exige esclarecimento antes de ação irreversível.
2. Código, configuração, dados, commits e evidências de runtime para fatos implementados; contratos e decisões aprovadas para comportamento esperado. Divergência é incidente, não autorização para ignorar um lado.
3. PRs/issues e logs datados. Merge não prova deploy; CI não prova runtime.
4. Histórico de conversas: intenção/proposta, nunca prova isolada de execução. Use os rótulos VERIFICADO (referência e data), DECISÃO HISTÓRICA, PROPOSTA, NÃO VERIFICADO.

## Acervo preservado
[CONTEXTO.md](CONTEXTO.md) e [DOCUMENTACAO.md](DOCUMENTACAO.md) são baselines de agosto/2026, úteis para detalhes legados, não estado corrente. [Knowledge Base operacional](operations/README.md), [contratos](operations/CONTRACTS.md), [índice de incidentes](operations/incidents/FDG-INC-INDEX.md) e [RAG/MCP](operations/runbooks/OPS-INTELLIGENCE-RAG-MCP.md) permanecem autoridades especializadas. [Governança dos agentes](../AGENTS.md). Não duplicar runbooks nem indexar automaticamente conteúdo novo no runtime RAG.

## Persistência contínua
A documentação deve ser atualizada a cada marco relevante, sem depender do encerramento da conversa. Consulte [AGENTS.md](../AGENTS.md) para a regra canônica e [SESSION_HANDOFF](SESSION_HANDOFF.md) para o último checkpoint. A main continua referência canônica; trabalho não integrado deve ser localizado pela branch e PR, com estado separado e autorização preservada. Não confundir documentação datada com telemetria contínua automática.
