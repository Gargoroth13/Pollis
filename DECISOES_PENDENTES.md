# Polis — Decisões pendentes do Game Director

O que ainda depende do GD. O que já funciona com valor ou regra provisória **não** está aqui: está em `DECISOES_PROVISORIAS.md` (PV-01 a PV-49), pronto para aprovar, modificar ou rejeitar item a item. Este arquivo não é fonte de regra.

> P-01 a P-17, D-04, D-07, D-08, D-13, D-18b e D-19 foram respondidas pelo mandato de 2026-12-27 e estão implementadas. O que cada uma virou está na coluna "Origem" do registro de provisórias.

## A. Antes do Bot Test

| Id | Decisão | Situação hoje | Recomendação do Dev |
|---|---|---|---|
| R-01 | Aprovar, modificar ou rejeitar PV-01 a PV-49 | Todas em vigor, provisórias | começar pela PV-03, PV-05 e PV-41 (preço e subsídio): os ensaios mostraram que o preço da comida sobe sem parar. Depois PV-06 (dívida), PV-18 (escolas), PV-30 (perda de mandato), PV-33 (materiais), PV-34 e PV-35 (combate) |
| D-05 | Valores do cenário oficial: dinheiro por jogador, empresas, estoques, governos, tamanho do mundo | R$ 5.000 por jogador nos ensaios; o resto sai de `bots/experiments.py` | manter R$ 5.000; incluir uma Construtora e a cadeia de materiais; duas empresas por etapa da comida, no mínimo; Dono com salário. Medições em `docs/simulacoes/2026-12-28-ensaios-finais.md` |
| R-02 | Máquina do Bot Test | 1.000 Bots ficam no limite em 2 núcleos: de 81 a 108 decisões por segundo conforme o dia, para cerca de 90 necessárias | 4 núcleos; repetir `bot_benchmark` nela |
| R-03 | Autorizar o início do Bot Test | Não autorizado | depois de R-01 e D-05 |

## B. Regras que faltam, com parte do sistema parada

| Id | Decisão | Origem | O que está parado | Recomendação do Dev |
|---|---|---|---|---|
| R-11 | Compra de emergência do hospital quando **nenhuma** loja vende comida | mandato 3.3 ("Mercado varejista"); ensaios de 2026-12-28 | Sem loja aberta, só um contrato do Município com uma fábrica alimenta os internados. Num país inteiro internado, isso levou de 1 a 2 dias; aceitando a Indústria, foi no mesmo dia | aceitar oferta da Indústria só nesse caso. Já existe como chave de ensaio (`hospital.emergency_wholesale`), desligada no jogo |

> R-04 a R-08 foram implementadas em regra provisória pelo mandato de 2026-12-30: IPTU (PV-42, desligado), reajuste de aluguel na renovação (PV-43), campanha de saúde (PV-44, desligada), mensagens (PV-45) e empresa inquilina (PV-46).

## B2. Economia: decisões de estrutura

O ensaio mostrou que estas quatro não se resolvem mudando um número. Medições em `docs/simulacoes/2026-12-30-ensaios.md`.

| Id | Decisão | O que foi medido | Recomendação do Dev |
|---|---|---|---|
| E-01 | De onde vem a renda de quem não tem empresa nem cargo | Alimentar uma pessoa pede cerca de 3 Trabalhar por dia, a R$ 5 cada: R$ 13 de salário por dia, contra R$ 38 a R$ 55 de comida. Num mundo que só produz comida, de 5 a 9 pessoas em cada 40 recebem salário numa semana | mais trabalho pago desde o primeiro dia (obras, escola, hospital, quartel), com folha pública paga pela dotação; não aumentar o capital inicial, que só adia |
| E-02 | Produtividade: quanto a skill e a especialização multiplicam a produção | Um Trabalhar na Matriz passou de 3,4 para 13 a 19 unidades em 60 dias, com o salário parado. Cada ganho de skill tira emprego | reduzir o ganho por nível, ou fazer o salário acompanhar a skill. Os números do ensaio de comparação estão no documento |
| E-03 | Uma referência de preço só, para atacado e varejo | O pão da fábrica e o da loja têm a mesma referência e a mesma margem máxima: a fábrica única cobra o preço da loja, e a loja trabalha com prejuízo | referências separadas para o que se vende a empresas e o que se vende a pessoas |
| E-04 | Mudar o salário de quem já está empregado | Não existe ação: o Dono só pode demitir e abrir outra vaga | uma ação de reajuste, com aceite do empregado quando for para baixo |

## C. Sem urgência

| Id | Decisão | Origem | Situação hoje | Recomendação do Dev |
|---|---|---|---|---|
| P-14 | Nutrição e Saúde: quem come só quando a Nutrição cai abaixo de 10 perde Saúde sempre | 04; ensaios | É balanceamento | manter 8 |
| R-09 | Quem sanciona leis enquanto só há Presidente provisório | mandato 5.3; PV-29 | Ninguém: a lei espera um Presidente eleito e, enquanto espera, bloqueia outra proposta da mesma lei. **Pode esperar sem fim** se ninguém cumprir os requisitos da Presidência (90 dias de conta e um mandato de Governador). Não aconteceu nos ensaios, nem no de 200 dias | sanção tácita depois de 7 dias sem Presidente |
| R-10 | Estado dos documentos `03`, `06`, `11`, `19` e `25` (REVIEW) | `TASK.md` | As dependências de execução citadas neles foram implementadas | passar a FINAL — BOT TEST depois de R-01 |

## Divergências de documentação encontradas

- `11` diz que a lei de subsídio, o teto de preço e o imposto por cidade existem; a `D-14` os deixava fora por falta de sistema. Hoje os três sistemas existem e as leis estão no catálogo; IPTU, controle de aluguel e campanhas entraram em 2026-12-30, em regra provisória.
- `19` §19.17 fala em ações "Suprimir" e de protesto; a implementação conta a presença, sem botão (PV-35).
- `19` §19.7.1 e §19.48 mandam o custo da milícia ao sumidouro, e o `02` manda a melhoria de empresa à União: as duas regras convivem, e a implementação seguiu cada documento.
- `19` cita que a milícia compra no Varejo; nenhum insumo militar tem canal de Varejo no `22`. Hoje ela só se abastece por Requisição Especial e produção própria.
