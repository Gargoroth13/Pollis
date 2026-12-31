# Polis — Decisões pendentes do Game Director

O que ainda depende do GD. O que já funciona com valor ou regra provisória **não** está aqui: está em `DECISOES_PROVISORIAS.md` (PV-01 a PV-49), pronto para aprovar, modificar ou rejeitar item a item. Este arquivo não é fonte de regra.

> P-01 a P-17, D-04, D-07, D-08, D-13, D-18b e D-19 foram respondidas pelo mandato de 2026-12-27 e estão implementadas. O que cada uma virou está na coluna "Origem" do registro de provisórias.

## A. Antes do Bot Test

| Id | Decisão | Situação hoje | Recomendação do Dev |
|---|---|---|---|
| R-01 | Aprovar, modificar ou rejeitar PV-01 a PV-49 | Todas em vigor, provisórias | começar pela PV-03 e PV-41 (preço e subsídio): com os Bots corrigidos o preço não dispara mais. Depois PV-06 (dívida), PV-18 (escolas), PV-30 (perda de mandato), PV-33 (materiais), PV-34 e PV-35 (combate) |
| D-05 | Valores do cenário oficial: dinheiro por jogador, empresas, estoques, governos, tamanho do mundo | R$ 5.000 por jogador nos ensaios; o resto sai de `bots/experiments.py` | manter R$ 5.000; incluir uma Construtora e a cadeia de materiais; duas empresas por etapa da comida, no mínimo; Dono com salário. Recomendações item a item na seção E de `docs/relatorios/2026-12-30-quarto-mandato.md` |
| R-02 | Máquina do Bot Test | 1.000 Bots ficam no limite em 2 núcleos: de 77 a 108 decisões por segundo conforme a hora, para cerca de 92 necessárias | 4 núcleos; repetir `bot_benchmark` nela |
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
| E-01 | De onde vem a renda de quem não tem empresa nem cargo | Produzir a comida de um país pede de 1 a 5 Trabalhar por pessoa por dia, e poucos fazem a maior parte. Em dois ensaios de 200 dias o trabalhador mediano ganhou R$ 1.731 e R$ 2.140 em salários e gastou R$ 5.428 e R$ 4.619 em comida: a diferença saiu dos R$ 5.000 iniciais. Com pão a R$ 6 e comida sobrando, 24 e 9 de 64 pessoas foram internadas por fome mais de uma vez | mais trabalho pago desde o primeiro dia (obras, escola, hospital, quartel), com folha pública: mais de 94% da dotação da União continua parada depois de 200 dias. Não aumentar o capital inicial, que só adia |
| E-02 | O salário deve acompanhar a produtividade? | A skill faz um Trabalhar na Matriz passar de 3 para até 25 unidades em 60 dias, com o salário parado em R$ 5. O ganho vira pão mais barato, o que ajuda quem compra, mas não chega a quem trabalha. **Reduzir a produtividade não resolve:** com o ganho a um quarto, o ensaio de 200 dias teve crise sistêmica e 32 de 64 pessoas internadas mais de uma vez | manter a produtividade e fazer o salário subir com a skill, dentro do limite S que o `01` §1.7 já define. Não foi ensaiado: depende da regra |
| E-03 | Uma referência de preço só, para atacado e varejo | O pão da fábrica e o da loja têm a mesma referência e a mesma margem máxima: a fábrica única cobra o preço da loja, e a loja trabalha com prejuízo em 9 de 11 ensaios da matriz | referências separadas para o que se vende a empresas e o que se vende a pessoas |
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
