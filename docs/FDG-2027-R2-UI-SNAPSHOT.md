# FDG-2027 R2 — adaptador de apresentação 2027 (candidato)

Data: 02/01/2027. Branch `feat/fdg-2027-temporada-r2`. Base main `8ed3b431d3816356c94b228c51dd1e8d66564fbe`. O envelope abaixo é **somente de leitura para a UI**; não substitui fonte, motor, integração operacional ou contrato matemático. Não existe produtor ou publicação do envelope nesta execução. A E2 deverá mapear dados certificados e autorizar a alimentação e eventual ativação.

## Descoberta e escopo

O manifesto documental `/temporadas/2027/manifest.json` pode anunciar `divisions.A.ui_snapshot` ou `divisions.B.ui_snapshot` com o caminho exato `/temporadas/2027/serie-a/ui-snapshot.json` ou equivalente B. Sem anúncio, não há consulta ao envelope, nem tentativa na raiz 2026. O envelope tem `schema:1`, `temporada:2027`, `divisao:"A"|"B"`, `status:"published"`, `revision` não vazia e `atualizado_em` ISO válido. Falha ou divergência preserva a apresentação documental; nenhum dado é fabricado.

| Seção do envelope | Regras de apresentação |
|---|---|
| fixtures | Lista opcional. IDs documentais exclusivos, clubes pertencentes à divisão, rodada 1–38, mando distinto, sem repetição de confronto ou clube na rodada. Série A exige identidade exata da tabela CBF. Estado pre/in/post/postponed; PRE não admite placar, IN/POST requer placar não negativo inteiro, data 2027 e ID ESPN numérico reconciliado. ID documental nunca é tratado como ESPN. |
| standings | Recortes geral, turno, returno, mandante, visitante, last5, last10. Cada recorte tem 20 IDs únicos; a ordem e os valores são os publicados, sem cálculo de tabela na UI. Campos: pontos, jogos, vitorias, empates, derrotas, gp, gc, sg, ca, cv, aproveitamento. |
| probabilities | Bloco com status certified, temporada/divisão exatas e rows por club_id; indicadores publicados, faixa/posição, explicação/evolução. Não calcula chances. |
| pregame | Bloco certificado e segregado. ref_cbf e event_id devem concordar com o confronto; calculado_em anterior ao kickoff; mandante/empate/visitante em percentuais 0–100. Não admite hindsight. |
| performance | Bloco certificado e segregado; rows por club_id com indice, ataque, defesa, dominio, eficiencia, disciplina e af_squad publicados. |
| players | Bloco certificado e segregado; rows com club_id, player_id, nome, posicao, minutos, gols, assistencias, participacoes, jogos, médias, rankings, af_player, rank_funcao e confianca. Sem nota não representa zero. |
| accuracy | Bloco certificado e segregado, avaliadas, ved_pct, placar_exato_pct, top3_pct, brier, log_loss, calibracao e auditoria. Não recalcula métricas. |
| competition | Objeto no formato legado, com temporada/divisao exatas e jogos vinculados a FINAL publicado pelo mesmo ID, equipes e placar. O renderizador legado é reutilizado; abertura da ficha usa ref_cbf reconciliada. |
| rosters | rows por club_id; nome, posicao, numero. Não infere transferências nem vínculos. |

Links de transmissão e vídeo exigem HTTPS. Valores ausentes são representados por travessão. A UI não atesta autenticidade do produtor por conta própria; a publicação futura deverá associar revisão, evidências, fonte, direitos e validações do pipeline existentes. Os estados certificados do envelope são uma expectativa de integração, não certificação de AF-Player ou AF-Previsão.

## Central Ao Vivo

O runtime original mantém fontes, URLs, proteção FINAL, lógica de placar, periodicidade, fallback e demais competições. O recorte da agenda/renderização separa ano BRT e liga BR A/B; cache 2026 preservado com nome original, cache 2027 segregado. A probabilidade existente só é lida se temporada publicada corresponder ao contexto A. Não se cria consulta nova a bra.2: uma partida B só poderá aparecer se houver agenda e cobertura autorizada. A opção Todas as competições preserva entrada para ambas as séries e demais torneios; rotas históricas mantêm indicação de museu.

## Estado de aceite

Paridade de apresentação ampliada e testada com fixtures locais. **Candidato ainda não homologado integralmente.** O simulador 2027 continua bloqueado até identidade operacional/regras elegíveis; o novo envelope não é produtor real, não equivale aos contratos completos de AF-Player/Squad/Score e não ativa a Série B. Detalhes avançados, gráficos, interações e todos os gates de publicação ainda precisam de revisão integral. A CI de PR não foi disparada. Nenhum merge/deploy, chamadas API-Sports ou IA, novos cálculos, alertas ou envios.

A prévia de continuidade foi produzida sobre o build local anterior e atualizada com os arquivos alterados, sem reempacotar dados operacionais ou republicar. O rebuild limpo integral precisa das dependências do projeto e permanece como gate. Não usar candidato como pacote de publicação.


## FDG-2027 R2 — PR #130, rodada inicial de homologação (02/01/2027)

[PR #130](https://github.com/LAERCIOREHEM/formuladogol/pull/130), HEAD testado `06129f6d1e8dc16581077852d04f07ed1f9841e1`, main `8ed3b431d3816356c94b228c51dd1e8d66564fbe`. O proprietário autorizou merge e deploy condicionados à homologação integral. Prévia local visualizada; nenhum merge ou deploy efetuado.

Regressões confirmadas por logs: [SC-R4 53339242514](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242514) montagem mínima sem af-core-manifest; [certificação pública 53339242550](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242550) teste novo aplicado ao layout antigo publicado; [CI R2 53339242678](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339242678) dependências numpy/requirements AF ausentes na montagem limpa. Correções agrupadas: fallback histórico se core ausente, smoke público pelo SHA efetivamente publicado, dependências pinadas já usadas em Pages, seleção da divisão nas rotas documentais e regressão SC-R4 ajustada à navegação A/B. Sintaxe Python/JS validada localmente; correções ainda não homologadas por CI. Não flexibilizar integridade de produção.

Próximo gate: consultar checks da PR no novo HEAD. Não refazer os testes de HEAD anterior para obter os mesmos resultados. Ainda revisar paridade funcional avançada (AF, detalhes e simulador em estado condicional); produção permanece 2026 até aceite integral. Nenhuma ativação de modelos, consulta API-Sports, IA paga, simulação ou envio.


## 02/01/2027 — FDG-2027 R2, fechamento da paridade de pré-temporada (PR #130)

A revisão `2bc9fc61bd16dbe632e34e53d12aafebffd1db37` concluiu **22/22 workflows aplicáveis SUCCESS**, sem falhas; o SL02 integrado foi SKIPPED pela condição específica de branch. [CI R2 53339815834](https://github.com/LAERCIOREHEM/formuladogol/actions/runs/53339815834/job/165189449821) comprovou dependências, integridade documental, derivações, montagem limpa e regressão de navegador. SC-R4 53339815926, smoke público 53339815979, SC-HF2 53339815974 e PMDG 53339815960 SUCCESS. A autorização de merge/deploy de E1 permanece condicionada aos gates e paridade.

Fechamento agrupado das lacunas de apresentação: modos comparativo/compacto/rápido realmente distintos, detalhamento de provas/vias, gráfico de evolução e compartilhamento 2027, patamares e objetivos por clube; seis métricas AF-Score, comparação de 2/3 clubes com histórico de mesma amostra, cobertura AF-Squad e ordenação por diferença publicada; AF-Player com todos os cortes de minutos, filtros, liderança por função, cobertura, confiança, identidade, detalhe e atletas sem nota; cartões/placar modal/top 3 da ficha, últimos jogos, elencos e mercado por categoria, cobertura de acurácia, links históricos explícitos. Simulador com calendário, progresso, controles, tabela de cenário e cache por edição/divisão. O cálculo determinístico original é reutilizado com contexto explícito; a interface só aceita palpites se A tiver 380 identidades operacionais e manifesto + contrato certificado de regras compatíveis. B permanece visível, sem assumir regras A. Nenhum gate de simulação é anunciado pelo manifesto atual. Nenhum novo algoritmo, modelo, forecast, rotina de escrita ou chamada paga.

Validação local: 280 combinações de abas, 10 larguras × 2 temas × 2 divisões; 380 confrontos, 38 do Bahia, acervo, PWA, navegação, zero erros JS; 132 requisições externas bloqueadas; teste do envelope e da interface efetiva com fixtures sintéticas (vias, gráfico, objetivos, comparação, cobertura, atletas sem nota, minutos, identidade de fixture e isolação A/B); teste dos controles do simulador com callback stub e palpite manual preservado, sem invocação de motor real. PMDG 19 documentos. Novo HEAD deve passar CI; autorização não autoriza E2.

Escopo de aceite E1: apresentação navegável, estados iniciais, contratos de leitura e interação demonstrados sem fonte real. E2 permanece necessária para produtor 2027, cobertura B, elegibilidade de regras, reconciliação e publicação de dados, AF e testes de integração operacional. Não declarar AF/ESPN/API-Sports 2027 certificados, nem reusar 2026 como 2027. A edição 2026 e os motores/workers/provedores permanecem preservados; a pré-temporada não é certificação esportiva. Estado: correções de paridade prontas para CI final; sem merge/deploy até aprovação integral.

### Extensões opcionais somente de apresentação

- `probabilities.rows`: `detalhes` (provas estruturais, motivos e exibição), `vias` por destino, `evolucao` datada de 2027; formatação do AF original. `objectives` certificado: `levels` com `probabilidade_pct`, `titulo`, `libertadores`, `sul_americana_ou_melhor`, `permanencia`, `club_needs` por `club_id` e nível. Valores ausentes não são calculados.
- `performance.rows`: dimensões, `avaliados`, `participantes`, `minutos`, `delta_pos` publicado. `performance.history`: quadros fechados, 20 clubes únicos, mesmo número de jogos por clube, `jogos_por_clube`, `rows`. `players.coverage`: `detailed`, `catalogued`, `identity_unresolved`; linhas podem conter `delta`, `cobertura`, `identidade`, `clubes`, sem imputar nota. `transfers` certificado por clube, `tipo` Chegadas/Saídas/Empréstimos/Retornos, `nome`, `origem_destino`, `data`.
- `pregame.rows`: placar modal inteiro e top 3 opcionais; mesma identidade e pré-jogo já validados. `fixtures.cartoes`: jogador/tipo/minuto apenas de fonte publicada. `accuracy`: `finais`, `uniao_acertos`, `sem_previsao` opcionais.
- `simulation`: bloco certificado de A e manifesto `divisions.A.simulator_ruleset` ambos com `existing-hf2-br-a`, a serem autorizados na E2 somente quando compatibilidade regulamentar for comprovada. Exige os 380 confrontos reconciliados (IDs, kickoff, PRE/POST), classificação de 20 clubes e contagem factual de participações coerente. Não utiliza disciplina de 2026 nem inventa cartões; empates condicionados continuam não certificando vagas. Cache manual `fdg-sl02:sim:2027:A` segregado da base 2026. Não existe ativação real nesta execução. B aguarda contrato próprio.
