# FDG-UX-R9 — Objective Intelligence Recovery & Functional Parity

## Fonte e contrato
Recuperação de `renderPointsThresholds` (js/br-estatisticas.js) e `renderObjetivosTime` (index.html). Usar exclusivamente JSON publicado `dados-br/probabilidades-por-pontuacao.json`, já listado no manifest e na publicação, 11 níveis, AF1.3/2M. Exigir hash comum com prob/audit e classificação/resultados reconciliados. Ausência/inconsistência => aviso localizado, sem fabricar metas, sem bloquear tabelas existentes. Valores nulos não são zero. O painel usa pontos/jogos da classificação consolidada, mesmo em recortes ou live; prova estrutural deriva exclusivamente de flags coerentes, chance de permanência/continental por complemento dos eventos exclusivos. Patamar geral não é chance individual condicionada; combinação V/E é apenas aritmética de pontos. Não ativar 2027. Preferência local de clube/nível; link entre abas. 

## Inventário estático de paridade (base b9acf7d109f3ec17ca79fe57592e70ddb9584011)
Inspeção de index.html, estatisticas.html, js/br-estatisticas.js e app.js/overlay.py. Não equivale a auditoria comportamental exaustiva; os recursos não abrangidos são candidatos a investigação, não autorização para alterar.

| Recurso legado | Equivalente SL02 / situação |
|---|---|
| Tabela e recortes | tableView/aggregate: preservados; liveProjection na geral |
| Probabilidades, vias e histórico do clube | prob/uxClubIntel: presentes; verificar paridade de detalhamento legado (renderProbabilityEvolution, renderProbabilityAudit, renderProbabilityEvaluation) |
| O que seu time precisa? | recuperado R9 (r9TeamNeeds) |
| Pontuação por objetivo | recuperado R9 (r9Thresholds) |
| Artilharia e assistências | players; participação e AF-Player adicionais |
| Raio-X por jogo | games e páginas nativas de jogo; verificar filtros estatísticos por partida do legado |
| Gols por clube (renderClubGoals) | candidato a lacuna de acesso direto; não restaurado nesta entrega |
| Campeonato, público e renda | performanceCompetition; verificar paridade de métricas detalhadas e sequências |
| Ranking AF-Score | collectivePerformance; comparação 2–3 clubes restaurada R8 |
| Acurácia | accuracy e link operacional; não presumir paridade integral de auditoria |
| Metodologias, histórico detalhado e avaliação | method/uxClubIntel/accuracy; comparar conteúdo integral das seções legadas |
| Jogos, resultados, transmissão, agenda | games e agenda nativa; verificar equivalência de filtros e dados não Brasileirão |
| Museu, clubes, análises, alertas, PWA, privacidade | rotas e páginas nativas preservadas pelo overlay; regressão existente |
| Áreas antigas de bolão e administração | fora do escopo público; não restaurar sem autorização |

P1: auditoria comportamental de filtros/indicadores, histórico geral do AF, Gols/clube, metodologia e acessos diretos; registrar decisão de restaurar vs acesso nativo antes de codificar. R9 não declara paridade integral. 

## Gates
Testes determinísticos + oito combinações viewport/tema usando as MESMAS funções de assertiva do smoke público; verificar 44 células, 11 níveis, 20 clubes disponíveis, quatro objetivos, três clubes (campeão/rebaixado/disputa), recortes, persistência/reload, ausência em prévia 2027 e R8. CI integrada, aprovação de merge/release e smoke público separado. Nenhuma API paga. [PR da branch](https://github.com/LAERCIOREHEM/formuladogol/pulls?q=is%3Apr+head%3Afdg2027%2Fux-r9-objective-intelligence).


## FDG-UX-R9-R1 — Universal Club Identity & Season Navigation Intelligence (30/11/2026, 22h47 BRT)
Mesmo escopo/branch da [PR #102](https://github.com/LAERCIOREHEM/formuladogol/pull/102), autorização de implementação, não merge. Causa: catálogo de 2026 limitado a 20 clubes; cabeçalho selecionava 2026 fixamente. Catálogo independente de 40 identidades e 40 SVGs locais, fonte de terceiros fixada em [JoseArroyave/football-logos@5ab11fe](https://github.com/JoseArroyave/football-logos/tree/5ab11fed47427b3003f4b276554491fe683387b1/logos/brazil); não são certificação de autoria oficial. SVGs inspecionados para conteúdo ativo/referências externas, raster incorporado PNG permitido. Não alterar dados-br/clubes.json, filtros/modelos/2026. Escudos novos exclusivos da prévia; fallback sigla se asset indisponível. Cabeçalho e seletor inferior refletem rota/temporada, 2026 continua vigente, sem ativar 2027; link superior permite retorno, recarga/tema preservam rota. Atualizar cache shell/app/css e overlay/rollback; testes integrados e públicos verificam imagens decodificadas de origem local, correspondência nome/arquivo, dois anos, reload/tema, sem escudos em vagas pendentes. CI pendente do novo head. #95/#98/#101 independentes, sem API paga/merge/deploy.


### Correção de homologação R9/R1
CI 46553723219 do head 318c77f falhou em duas causas verificadas: overflow da matriz de patamares em 320 px e FileExistsError em qa.py após a criação da pasta de evidências R9. Corrigidos dimensionamento intrínseco do grid/scroll local, mkdir idempotente e rollback de diretórios vazios pertencentes ao ledger. Acrescentado gate XML e decodificação dos 40 escudos locais (sem consultas externas), preservadas todas as assertivas de navegador. CI do head anterior não certifica o R1. Conferir nova execução e publicar somente após autorização. 
