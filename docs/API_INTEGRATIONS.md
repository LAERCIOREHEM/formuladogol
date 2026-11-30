# Integrações e custos
| Fonte/serviço | Uso | Regra |
|---|---|---|
| ESPN | resultados/scoreboard, standings, summaries, eventos | preservar último snapshot íntegro; normalização/identidade |
| CBF | calendário, súmula, relatório, borderô | autoridade documental; checar data e competição; PDF ausente não autoriza estimativa |
| GE/Gato Mestre, imprensa, clubes | público/renda e mídia | bloco por jogo, evidência por campo; respeitar direitos |
| YouTube/GE TV/CazéTV | mídia/transmissões | links oficiais e escopo correto, sem republicar conteúdo indevido |
| API-Football/API-Sports | estatísticas individuais e pesquisa | PRO observado 29/11, 7.500/dia, 300/min, vencimento 25/12/26; não assumir renovação. R6 propõe 80/24h móvel, reserva compartilhada 150, 12s entre chamadas; PR95, não main |
| Gemini/OpenAI/Workers AI | descoberta e editorial opcionais | não autoridade factual; quotas atômicas e backoff |
| Cloudflare | Workers, D1, DO, billing, health | faturamento atrasado não equivale zero nem teto garantido |
| Supabase | feedback e legado | menor privilégio e RLS quando aplicável |
| GitHub | Actions, Pages, artifacts e commits | filtros de gatilhos; não rodar jobs com efeitos para validar docs |
| SMTP/Web Push | notificações | idempotência, não reenviar ambiguamente |

Cost Shield R2 (contrato, não medição atual): USD/dia <2 normal, 2–<5 observar, 5–<10 pausar opcionais, >=10 também secundários; projeção mensal >=50 alerta. Quotas dia/hora/partida: Gemini 80/40/10, OpenAI 32/12/6 (reserva 2), Workers AI 120/60/12. Confirmar código/telemetria antes de operar. [Contrato completo](CF-COST-SHIELD-R2.md). AFP-R6 separado do Hunter; 80 reservas AFP não comprovam 80 buscas de público.

Configuração: nomes apenas, sem valores: API_FOOTBALL_KEY (provedor), FDG_RESEARCH_ARCHIVE_KEY (arquivo privado), OPS_MCP_TOKEN (gateway opcional), GH_TOKEN (Actions, escopo mínimo). Outros nomes e configuração devem ser lidos nos workflows/templates atuais, sem copiar valores. [Segurança](SECURITY.md).
