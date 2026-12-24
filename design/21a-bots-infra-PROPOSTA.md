# 21a — Bots: infraestrutura da P1.18a — lacunas técnicas e interpretações (PROPOSTA)

**Status:** PROPOSTA — documento de apoio ao `21 — Bots para Testes de Beta` (FINAL — BOT TEST). Nada aqui altera o design; cada linha é uma lacuna
**técnica** onde o `21` é silencioso, a escolha feita para não bloquear e o que o GD pode revisar. Valores sem fonte: `bots/params.py::parameter_table()`.

## 1. O que a P1.18a entrega (app `bots`, migração `0001`)
Entidade **Bot** (conta de jogador normal + identidade administrativa), **execução** (`BotRun`: versões, seed global, população-alvo, velocidade do relógio, contadores),
**Population Controller** (criação a 1 Bot por minuto REAL, configurável, até a meta; perfis escolhidos por lacuna de cobertura), **scheduler individual**
(avaliação variável por Bot, reproduzível), **observação restrita** (só o que o jogador veria), **máscara de ações** sobre o Action Registry compartilhado,
**ciclo de decisão** (observar → mascarar → política → ação pelo registro normal → logs → próxima avaliação), **logs de ação e de decisão**, **armazenamento
de experiência** (`next_observation`; reward é da P1.19), **seeds** reproduzíveis, **métricas de desempenho** por passada, **ferramentas de Admin** (congelar,
descongelar, remover, parar), **dashboard técnico básico**, **exportação** (`bot_test_AAAA-MM-DD.zip`) e os comandos `bot_run`, `bot_step`, `bot_export`.

**Fora desta etapa:** o modelo híbrido de RL, reward e exploração (P1.19); a lógica dos 10 arquétipos (P1.20); dashboards completos (P1.21); detecção de anomalias
e de lacunas de sistema (P1.22); enumeração de alvos para ações que exigem alvo (modelo da P1.19). A política desta etapa é **só de infraestrutura**.

## 2. Lacunas e interpretações
| # | Ponto | O que o design diz | Escolha técnica | Revisão |
|---|---|---|---|---|
| B1 | Intervalos entre avaliações (21 §21.4) | "variável"; sem valores | `[PROV]` 10–30 min de jogo depois de agir, 30 min–2 h sem ação, primeira avaliação espalhada em 0–60 min; sorteio pela seed do Bot | valores `[PROV]` |
| B2 | "1 Bot por minuto" (21 §21.2) | taxa padrão, configurável | Minuto **real** do servidor (não do jogo); o controlador recebe o instante real como parâmetro (testável); rajada máxima `[PROV]` 10 para recuperar uma pausa sem criar centenas de uma vez; ao atingir a meta, não acumula criações atrasadas | técnica |
| B3 | Cobertura (21 §21.2) | "maximizar a cobertura útil", sem proporção fixa | O próximo perfil usa o arquétipo e a especialização MENOS cobertos entre os ativos (desempate pela seed); as especializações acompanhadas são configuráveis por execução. Lacunas = valores abaixo da média da dimensão. A cobertura por **sistema efetivamente testado** (Mineração/Indústria/Medicina/Política do exemplo) exige dados de ação por sistema: P1.22 | refinar na P1.22 |
| B4 | Política-base | o RL é a P1.19; "sem LLM" | `UniformMaskedPolicy` (uniforme entre ações disponíveis **sem alvo**); versão `uniform_masked_v0`; serve só para exercitar o ciclo. Não é estratégia nem heurística de jogo | substituída na P1.19 |
| B5 | Máscara (21 §21.21) | ações disponíveis | Disponibilidade GERAL do próprio registro (`players.registry.available_actions`); a execução revalida tudo. Ação fora da máscara nunca é executada: `POLICY_ILLEGAL_ACTION` | técnica |
| B6 | Identidade do Bot | contas reais, nunca NPC (21 §21.60, cenário) | `Usuario` sem senha utilizável (`bot-<execução>-<n>`) + `Player` criado por `create_player` (mesmos ganchos, inclusive a dotação do cenário) + linha `Bot` só visível a Admin | técnica |
| B7 | Dotação inicial (21 §21.60, cenário) | lançamento explícito de emissão do cenário; ausente recusa | Nada novo: é o gancho do jogador (`ledger.integration`). Cenário ativo sem a linha `player` → `create_bot` recusa (nenhum Bot criado) | — |
| B8 | Nome do arquétipo 2 | `21` §21.6 diz "Magnata"; CLAUDE.md §8 diz "Otimizador" | Chave `magnate` (Otimizador + Riqueza); "Otimizador" é a PERSONALIDADE | nome |
| B9 | Informação do Bot (21 §21.17) | só o que o jogador vê | A observação desta etapa é o estado PRÓPRIO (`players`/`ledger`); informação pública (preços, leis, vagas) entra com cada sistema que a expuser ao jogador; `ALLOWED_KEYS` é conferido por teste | cresce com os sistemas |
| B10 | Arquivos de exportação (21 §21.53) | lista de 11 arquivos | 9 produzidos; `training_metrics` (P1.19) e `economy_daily` (P1.21) listados como pendentes em `run.json`; `anomalies.csv` traz só falhas técnicas registradas (P1.22 cobre a detecção) | pendências declaradas |

## 3. Garantias testadas
Um Bot só é avaliado quando vencido, no máximo UMA ação por avaliação, pelo `execute_action` do registro (Energia, requisitos e cooldowns normais); Bot congelado/removido nunca é
avaliado; o `wake` só antecipa; a política recebe somente observação, máscara e gerador aleatório; o reward nunca existe antes da ação; exceções da política e da execução viram registros
(`POLICY_EXCEPTION`, `EXCEPTION`), nunca são engolidas; criar Bot não cria dinheiro; a mesma seed global reproduz os perfis, as seeds e os primeiros agendamentos.
Concorrência (PG-only, `CROSS_ROW`): dois trabalhadores no mesmo Bot geram uma única avaliação; passadas simultâneas do controlador não duplicam criações.

## 4. Agente: o que mudou depois dos primeiros ensaios válidos (2026-12-24)

Escolhas **técnicas** do agente de teste (21 §21.31, §21.59). Não mudam regra do jogo, não dão ação exclusiva nem informação que o jogador humano não veja. Todas se trocam num ensaio com `--agent` ou no código indicado, e o relatório do ensaio registra as que valeram.

| Achado no ensaio | Causa | Correção | Onde |
|---|---|---|---|
| Todos hospitalizados com comida à venda e dinheiro na conta | Desconto 0,9: a hospitalização, 50 ou mais decisões adiante, valia 0,5% do reward | Desconto 0,98 | `tuning.discount` |
| Estudar valia mais do que a fome custava | Peso de sobrevivência baixo em quase toda personalidade | Peso 1,5 somado a todas | `tuning.survival` |
| Primeiros dias perdidos até "descobrir" que comer resolve | Modelo novo não sabe nada | Heurística da fome: ponto de partida, que o aprendizado pode vencer | `tuning.hunger` |
| O Bot não aprendia a comprar comida | O alvo da compra só trazia o número da oferta | O modelo vê o produto do anúncio, público no Mercado | `bots/visible.py` |
| Toda ação já usada parecia pior do que uma nunca tentada no hospital | A ação levava a culpa da situação | Valor da situação separado da vantagem da ação | `bots/model.py` |
| 55% das decisões sem ação | Desistia depois de quatro ações sem alvo | Procura até achar uma ação possível | `bots/policy.py` |
| Compra no anúncio mais barato falhava sempre | Loja sem Vendedor não atende (02 §11.2) | O Mercado mostra quem vende agora, para humanos e Bots | `market/search.py` |
| A única fazenda de trigo virou café; a única padaria virou queijaria | Bot trocava de produto só para experimentar | Trocar uma linha que está produzindo é proposto em 0,1% das vezes; empresa parada há dois dias pode trocar sempre | `targets.SWITCH_WORKING_LINE`, `business.idle` |
| As duas padarias mudaram de produto e ninguém ocupou o lugar, com o Pão a R$ 30 e dinheiro sobrando | Quem escolhia produto não olhava o Mercado | Em 80% das vezes, escolhe entre o que falta: alimento sem anúncio, produto pedido em ordem de compra e os insumos deles (informação pública) | `business.in_short_supply` |
| Padaria sem farinha com R$ 32 mil em caixa; moinho com farinha sem anunciar | O Dono não via o que a empresa pedia | A observação conta empresas com mercadoria parada e com equipe sem insumo; heurística do negócio | `bots/business.py`, `tuning.business` |
| Um jogador com 70 Pães e o vizinho sem nenhum | Compra sem limite | Não compra comida com 8 ou mais unidades em casa (cerca de 3 dias) | `targets.FULL_PANTRY` |
| 45 empresas sem nenhum funcionário | Fundar outra dava reward e não exigia nada | Só pensa em fundar outra quando as que tem já têm gente | `targets._found` |
| Lojas com comida e nenhum Vendedor; candidatos sem resposta | O Dono não percebia que faltava gente | A observação conta empresas sem quem produza ou venda, e se há candidato esperando | `bots/business.py` |
| Empregado trabalhava 3 vezes por dia e vivia do dinheiro inicial | R$ 5 por Trabalhar quase não mudava o reward | Heurística do emprego: ponto de partida pequeno | `tuning.job` |
| As duas fazendas paravam no segundo dia, com gente, energia e caixa | O Dono punha à venda a terra da própria fazenda (143 anúncios de imóvel em 10 dias) | Lote que abriga empresa não entra nos anúncios nem na mudança de uso; Matriz sem terreno procura lote rural | `targets._spare_titles`, `targets._landless` |
| Nenhum modelo novo era aprovado depois do quarto dia | A avaliação cortava o retorno no fim do lote e punia quem previa além dele | Retorno completado com o valor que o próprio modelo dá à última situação | `learning._measure` |
| Hospitalizado consultava o jogo inteiro a cada avaliação (4 decisões por segundo) | Procurava alvo para toda ação possível | Limite de 12 consultas; depois espera | `policy.MAX_CONSULTED` |

Medida do efeito do aprendizado: `docs/simulacoes/`, ensaios `nolearn_*` (mesma semente, mesmo agente, modelo neutro do começo ao fim).
