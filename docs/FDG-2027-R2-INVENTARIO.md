# FDG 2027 R2 — inventário e pendências

Diagnóstico e candidato de trabalho em 02/01/2027, branch `feat/fdg-2027-temporada-r2`, base `8ed3b431d3816356c94b228c51dd1e8d66564fbe`. Este documento descreve trabalho em andamento e não certifica paridade funcional, CI integral, merge ou produção.

## Interface e estado inicial

| Área | Implementação local | Limitação pendente |
|---|---|---|
| Cabeçalho e série | Mantidos logo, tema e seis menus, com seletor A/B e preservação de contexto. | Validar todos os fluxos e links de páginas nativas e PWA. |
| Estatísticas | Sete abas acessíveis, tabela alfabética inicial, recortes e valores ausentes protegidos. | Conectar todas as visões de 2027 às fontes futuras e comprovar paridade funcional completa. |
| Probabilidades | Indicadores e modos de visualização iniciais, dados ausentes marcados. | As funcionalidades de detalhes, evolução e cálculo de 2027 não estão conectadas. Modelo permanece inativo. |
| Simulador | Estrutura por rodada, confrontos documentais e campos de palpite desativados até a validação do calendário operacional e das regras. | Motor e palpites de 2027 não habilitados. Não há paridade com a tela original. |
| Desempenho | AF-Score, AF-Squad e comparativo visíveis, com controles iniciais. | Comparação e ranking com dados de 2027 ainda não conectados e não certificados. |
| Jogadores | Modos de artilharia, assistências, participações, AF-Player e filtros iniciais. | Leitura e apresentação real de elencos e notas 2027, detalhes e paridade completa pendentes. |
| Campeonato | A aba reutiliza o próprio renderizador legado, com filtros, ordenação, ranking, recordes e sequências. Dados de 2026 são rejeitados no contexto 2027. | A ligação das fontes reais de 2027 e a abertura integral de fichas continuam pendentes. O ensaio com dados sintéticos não certifica produção. |
| Jogos | 380 confrontos CBF da Série A, filtro de rodada e clube, datas como janelas e ficha documental navegável, sem IDs operacionais ou horários inventados. | Integração de transmissões, partidas detalhadas, dados operacionais e reconciliação de IDs pendente. Série B sem tabela documental. |
| Ao vivo | Link direto para a central existente e motor preservado. | A central usa bra.1 e chaves identificadas com 2026. Não há seleção funcional de Série B. Aviso visível na prévia. Não certificada para 2027. |
| Clubes | Seleção, favorito persistente, espaços de elenco e mercado e acesso aos 38 jogos documentais da A. | Composição e detalhes reais de elencos, projeções e paridade completa do Raio-X de 2027 pendentes. |
| 2026 | Acervo e interface histórica acessíveis, identificados explicitamente como 2026, sem selecionar 2027 no cabeçalho. | Verificar todos os links históricos, abas, PWA e compatibilidade com terceiros antes do merge. |
| Análises e Mais | Componentes originais preservados. Índice editorial com acesso ao arquivo de 2026 no Museu. | O índice usa temporada explícita ou, quando ausente, ano de publicação; validar o contrato editorial na alimentação de 2027. Confirmação visual e funcional exaustiva, inclusive rotas de terceiros, pendente. |

Os arquivos operacionais atuais `tabela.json`, `resultados.json` e `jogos.json` não declaram temporada ou divisão no nível raiz. Isso impede comprovar a separação 2026/2027 apenas pelo conteúdo desses arquivos; é necessário definir e verificar um adaptador por contexto e a reconciliação de IDs antes de ligar fontes reais. O Plano R2 exige autorização específica caso a solução altere contrato de cálculo ou fonte operacional. Nesta etapa não foi feita essa alteração.

A implementação de apresentação de 2027 é uma camada documental de pré-temporada. Ela ainda não pode substituir em produção a execução integral pedida, pois não reconcilia por completo os componentes originais e os dados esportivos por temporada. Não usar este checkpoint como autorização de merge ou publicação.

## Verificações locais e escopo

- Tabela básica reconsultada na CBF em 02/01 e comparada aos 380 registros extraídos. Referência 330 confirmada visualmente na 33ª rodada. Teste de 38 rodadas, 20 equipes, 19 mandos/visitas, IDs exclusivos e volta invertida passou.
- Montagem offline do site real a partir do repositório. SC-R2 científico `CERTIFIED_COHORT`, SC-R3 `OFFICIALLY_RECONCILED`, SC-R4 `PRESEASON_READY`, SC-R5 e contratos estáticos passaram. A montagem gerou arquivos derivados em worktree isolada, sem recalcular previsões.
- E1/E3/E4 derivados somente de histórico Git. 380 resultados, 198 previsões comprovadas, 101 acertos V/E/D, 30 placares exatos e 68 top 3. O teste de E3 na main sem derivação falhou por arquivo rastreado com 370 resultados. No build com geração oficial E1/E3/E4 passou. Não substituir o dado histórico manualmente.
- Os workflows de push [Data Pulse 53319535656](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53319535656) e [53321253502](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53321253502) passaram, respectivamente, nos checkpoints `4d718150b6f65dd4b048a32686ef978e46fcbdea` e `863727660b81683f6a528d0e1af6ad1c17870932`. A ficha documental adicionada após o segundo checkpoint passou em navegador local; os workflows não certificam a execução completa.
- Oito hashes de AF-Previsão preservados. A revisão congelada é `220baab945c65b13c18d68dfa91a3d2ffddee1ee57acff4eb94cf02842cc158f`.
- Campeonato comparado ao legado com dados históricos transformados somente na memória de teste. Resumo, ranking, renda, recortes do Bahia, datas, recordes e sequências coincidiram. A validação rejeitou dados marcados como 2026 no contexto 2027.
- Uma data posterior à primeira janela foi simulada offline: a interface deixou de afirmar 0/380 e passou a exibir dados aguardando atualização. Na ausência da base de Campeonato, público e renda também não afirmam zero pendências.
- 280 combinações de abas, duas séries, dez larguras e dois temas, navegação inicial, comparação de clubes, campos da ficha documental, ficha documental de partida, calendário filtrado para Bahia, histórico básico e preservação da série no acesso pela marca passaram em navegador local com provedores externos bloqueados. Os controles sem dados não constituem prova da paridade exigida.
- Teste histórico de classificação disciplinar e simulador em 20 combinações passou com 40 capturas. Teste de encerramento editorial e acurácia histórica em 20 combinações passou com 140 capturas. Não certificado o Ao Vivo 2027/B ou a execução ponta a ponta das integrações.
- O pacote de prévia foi validado com servidor local, política CSP que bloqueia conexões externas automáticas e service workers desativados. Nenhuma consulta API-Sports ou IA paga, notificação, merge, deploy ou alteração de engine. Os testes de navegação bloquearam requisições externas. Serviços de produção não foram acionados.

## Próximo trabalho necessário

1. Reusar e adaptar os componentes reais da interface atual para o contexto 2027, com contratos de dados segregados. Demonstrar filtros, detalhes, tabelas, métricas, execução e esvaziamento de todos os componentes com fixtures offline, sem alterar os motores certificados.
2. Completar a ligação de dados de Campeonato 2027 e a abertura da ficha da partida. O renderizador e os filtros legados já foram reutilizados e comparados offline com fixture sintética.
3. Tratar as referências de temporada, ligas e caches na Central Ao Vivo com compatibilidade para as demais competições, sem ativar coleta nem modificar algoritmos. Provar que a opção B não mostra a A com título equivocado.
4. Verificar a reconciliação de IDs e os campos de transmissão e de vídeo sem acionar notificações ou provedores pagos. Preservar a estrutura dos cards até a alimentação autorizada da execução 2.
5. Atualizar gates existentes ao contrato de rotas históricas, sem reduzir o rigor. Executar testes do repositório, PMDG, build, PWA, deep links, matriz completa e revisão visual. Revalidar `main` e os gatilhos de workflows.
6. Obter aprovação de revisão antes de merge e deploy, conforme a instrução da execução 1 no Plano R2. Certificar a produção somente após publicação autorizada.

## Handoff técnico para continuidade

- `research/fdg2027/sl02-release/app.js:render2027` carrega somente o manifesto de composição e a tabela básica CBF. As telas em `preseason-2027.js` são a apresentação documental; ainda não consomem os snapshots esportivos operacionais. Não confundir sua aprovação visual com prontidão do ciclo.
- `window.FDGChampionship.mount` em `js/br-estatisticas.js` usa o mesmo renderizador de público, renda, recordes e sequências do legado. Ele aceita objeto identificado com temporada 2027 e divisão compatível; a chamada atual do app fornece `null` e o callback de partida volta aos resultados. Ligar uma fonte e abrir ficha com IDs reconciliados é pendência explícita. A referência CBF da ficha documental não é ID da ESPN nem da API-Sports.
- `js/br-aovivo.js` mantém `DEFAULT_LEAGUE = "bra.1"`, caches de FINAL/estatísticas/transmissões nomeados para 2026 e tratamento específico de Série A. Não inferir suporte da B apenas pelo seletor. Preservar as outras competições, evento FINAL monotônico e o comportamento 2026; qualquer alteração de fonte ou contrato de cálculo depende da autorização específica prevista na seção 7 do Plano R2.
- Os dados esportivos, motores, Workers, prompts, automações e hashes de previsão foram preservados. Os testes de tela bloquearam provedores externos; não ativar buscas pagas, notificações, coletas reais ou novos cálculos durante a continuidade da execução 1.
- A CI nova `.github/workflows/fdg2027-r2-offline-ci.yml` só executa em PR; ela ainda não foi executada. Os dois workflows Data Pulse registrados acima passaram em commits anteriores. Reexecutar a validação aplicável no HEAD que vier a ser submetido; não equiparar os testes locais ou workflows anteriores a uma certificação de produção.

## Continuação de 02/01/2027 — candidato de revisão

O checkpoint acima foi ampliado. O adaptador de leitura e os novos testes estão documentados em [UI snapshot](FDG-2027-R2-UI-SNAPSHOT.md). Implementada descoberta opt-in por manifesto, validação de ano/divisão, identidade de fixture, estados PRE/IN/POST/adiado e exibição de dados publicados para classificação, probabilidades, desempenho, jogadores, acurácia, elenco, ficha, transmissão, público/renda e vídeo. Campeonato agora recebe o objeto elegível e resolve a ficha pelo ID reconciliado. A Central Ao Vivo filtra A/B/ano e usa caches segregados, sem modificar fonte/periodicidade/algoritmo de eventos; cobertura B ainda não ativada. Entrada raiz/PWA preserva escolha A/B e links documentais para 2026 são explícitos.

Evidências locais: teste Node de envelope, estados e escopo ao vivo; teste Chromium com interceptação de manifesto e dados sintéticos, A/B isoladas e ano inválido rejeitado; matriz anterior refeita nas telas impactadas (280 combinações, 127 requisições externas bloqueadas, zero erros JS); LiveState v7, sincronização de gols e E2 scorecards passaram; SC-R4 e SC-R5 verificados no staging de continuidade; oito pins FROZEN verificados. A geração direta SC-R2 sem derivações documentais deixou a ciência pendente, por isso os bytes científicos do build anterior foram preservados. Novo rebuild integral não realizado (BeautifulSoup ausente no ambiente). Teste integral de browser no último ajuste de campos avançados não substitui CI. A CI de PR continua não executada.

Pendente: homologação integral de paridade e dos gates de publicação a partir de build limpo, integração futura autorizada do produtor e testes reais E2; detalhes avançados de AF e simulador ainda não atingem a paridade plena. Não publicar este candidato. A entrega incremental prepara um worktree local e não altera main nem dispara workflows. O PowerShell foi revisado, mas não executado no Windows neste ambiente.


## FDG-2027 R2 — PR #130, rodada inicial de homologação (02/01/2027)

[PR #130](https://github.com/LAERCIOREHEM/formuladogol/pull/130), HEAD testado `06129f6d1e8dc16581077852d04f07ed1f9841e1`, main `8ed3b431d3816356c94b228c51dd1e8d66564fbe`. O proprietário autorizou merge e deploy condicionados à homologação integral. Prévia local visualizada; nenhum merge ou deploy efetuado.

Regressões confirmadas por logs: [SC-R4 53339242514](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242514) montagem mínima sem af-core-manifest; [certificação pública 53339242550](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242550) teste novo aplicado ao layout antigo publicado; [CI R2 53339242678](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242678) dependências numpy/requirements AF ausentes na montagem limpa. Correções agrupadas: fallback histórico se core ausente, smoke público pelo SHA efetivamente publicado, dependências pinadas já usadas em Pages, seleção da divisão nas rotas documentais e regressão SC-R4 ajustada à navegação A/B. Sintaxe Python/JS validada localmente; correções ainda não homologadas por CI. Não flexibilizar integridade de produção.

Próximo gate: consultar checks da PR no novo HEAD. Não refazer os testes de HEAD anterior para obter os mesmos resultados. Ainda revisar paridade funcional avançada (AF, detalhes e simulador em estado condicional); produção permanece 2026 até aceite integral. Nenhuma ativação de modelos, consulta API-Sports, IA paga, simulação ou envio.


## 02/01/2027 — FDG-2027 R2, fechamento da paridade de pré-temporada (PR #130)

A revisão `2bc9fc61bd16dbe632e34e53d12aafebffd1db37` concluiu **22/22 workflows aplicáveis SUCCESS**, sem falhas; o SL02 integrado foi SKIPPED pela condição específica de branch. [CI R2 53339815834](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339815834/job/165189449821) comprovou dependências, integridade documental, derivações, montagem limpa e regressão de navegador. SC-R4 53339815926, smoke público 53339815979, SC-HF2 53339815974 e PMDG 53339815960 SUCCESS. A autorização de merge/deploy de E1 permanece condicionada aos gates e paridade.

Fechamento agrupado das lacunas de apresentação: modos comparativo/compacto/rápido realmente distintos, detalhamento de provas/vias, gráfico de evolução e compartilhamento 2027, patamares e objetivos por clube; seis métricas AF-Score, comparação de 2/3 clubes com histórico de mesma amostra, cobertura AF-Squad e ordenação por diferença publicada; AF-Player com todos os cortes de minutos, filtros, liderança por função, cobertura, confiança, identidade, detalhe e atletas sem nota; cartões/placar modal/top 3 da ficha, últimos jogos, elencos e mercado por categoria, cobertura de acurácia, links históricos explícitos. Simulador com calendário, progresso, controles, tabela de cenário e cache por edição/divisão. O cálculo determinístico original é reutilizado com contexto explícito; a interface só aceita palpites se A tiver 380 identidades operacionais e manifesto + contrato certificado de regras compatíveis. B permanece visível, sem assumir regras A. Nenhum gate de simulação é anunciado pelo manifesto atual. Nenhum novo algoritmo, modelo, forecast, rotina de escrita ou chamada paga.

Validação local: 280 combinações de abas, 10 larguras × 2 temas × 2 divisões; 380 confrontos, 38 do Bahia, acervo, PWA, navegação, zero erros JS; 132 requisições externas bloqueadas; teste do envelope e da interface efetiva com fixtures sintéticas (vias, gráfico, objetivos, comparação, cobertura, atletas sem nota, minutos, identidade de fixture e isolação A/B); teste dos controles do simulador com callback stub e palpite manual preservado, sem invocação de motor real. PMDG 19 documentos. Novo HEAD deve passar CI; autorização não autoriza E2.

Escopo de aceite E1: apresentação navegável, estados iniciais, contratos de leitura e interação demonstrados sem fonte real. E2 permanece necessária para produtor 2027, cobertura B, elegibilidade de regras, reconciliação e publicação de dados, AF e testes de integração operacional. Não declarar AF/ESPN/API-Sports 2027 certificados, nem reusar 2026 como 2027. A edição 2026 e os motores/workers/provedores permanecem preservados; a pré-temporada não é certificação esportiva. Estado: correções de paridade prontas para CI final; sem merge/deploy até aprovação integral.
