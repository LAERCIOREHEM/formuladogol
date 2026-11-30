## Escopo e autorização
- Objetivo, branch/base SHA, autorização de merge/deploy (ou explicitamente não autorizado):
- Riscos, dependências, efeitos externos e custos:

## Evidências
- Commits, testes, CI, artefatos, publicação (quando autorizada):
- Estado: implementado / homologado / merged / publicado (separadamente):

## Checklist PMDG
- [ ] Li AGENTS e contratos pertinentes; preservei dados, segurança e funcionalidades.
- [ ] Persisti imediatamente CURRENT_STATE, SESSION_HANDOFF e documentos impactados no checkpoint (inclusive diagnóstico/decisão sem código); CHANGELOG/DECISIONS quando aplicável.
- [ ] Registrei pendências, riscos e próxima ação; sem secrets/PII.
- [ ] Validação documental e testes proporcionais executados; indiquei failures/skips.
- [ ] Sem chamadas pagas, merge ou deploy não autorizados.
- [ ] Registrei branch, base/head verificáveis, PR, trabalho não integrado, autorizações, testes e próxima ação; não dependi do encerramento da conversa. Agrupei as atualizações com a implementação e não criei execuções desnecessárias.
