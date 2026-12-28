# Polis — Decisões pendentes do Game Director

O que ainda depende do GD. O que já funciona com valor ou regra provisória **não** está aqui: está em `DECISOES_PROVISORIAS.md` (PV-01 a PV-41), pronto para aprovar, modificar ou rejeitar item a item. Este arquivo não é fonte de regra.

> P-01 a P-17, D-04, D-07, D-08, D-13, D-18b e D-19 foram respondidas pelo mandato de 2026-12-27 e estão implementadas. O que cada uma virou está na coluna "Origem" do registro de provisórias.

## A. Antes do Bot Test

| Id | Decisão | Situação hoje | Recomendação do Dev |
|---|---|---|---|
| R-01 | Aprovar, modificar ou rejeitar PV-01 a PV-41 | Todas em vigor, provisórias | começar pela PV-03, PV-05 e PV-41 (preço e subsídio): os ensaios mostraram que o preço da comida sobe sem parar. Depois PV-06 (dívida), PV-18 (escolas), PV-30 (perda de mandato), PV-33 (materiais), PV-34 e PV-35 (combate) |
| D-05 | Valores do cenário oficial: dinheiro por jogador, empresas, estoques, governos, tamanho do mundo | R$ 5.000 por jogador nos ensaios; o resto sai de `bots/experiments.py` | manter R$ 5.000; incluir uma Construtora e a cadeia de materiais; duas empresas por etapa da comida, no mínimo; Dono com salário. Medições em `docs/simulacoes/2026-12-28-ensaios-finais.md` |
| R-02 | Máquina do Bot Test | 1.000 Bots ficam no limite em 2 núcleos: de 81 a 108 decisões por segundo conforme o dia, para cerca de 90 necessárias | 4 núcleos; repetir `bot_benchmark` nela |
| R-03 | Autorizar o início do Bot Test | Não autorizado | depois de R-01 e D-05 |

## B. Regras que faltam, com parte do sistema parada

| Id | Decisão | Origem | O que está parado | Recomendação do Dev |
|---|---|---|---|---|
| R-04 | IPTU: quando cobrar, sobre que valor e o que acontece com quem não paga | 11 §11.3 (0% a 50% ao ano, padrão 1%); D-14; mandato 6.6 | O imposto não existe. Não liguei porque o mandato manda concluir a circulação antes de mexer em impostos, e ele tiraria mais dinheiro dos jogadores | cobrança mensal sobre `properties.params.VALUATION_*`, depois de medir a circulação |
| R-05 | Controle de aluguel: o que conta como reajuste | 11 (0% a 30%, padrão 10%) | A lei não existe: o contrato de aluguel tem valor fixo, e não há ação de reajustar | criar o reajuste na renovação do contrato e limitar ali |
| R-06 | Campanhas públicas temporárias: o que elas fazem | 09 §36; 11 | Não existem; o design dá custo, duração e intensidade, mas não o efeito | definir primeiro uma só (ex.: campanha de saúde que reduz a perda de Nutrição) |
| R-07 | Conversa na Requisição Especial da milícia | 19 §19.11 | A negociação funciona; as partes não conversam, porque o jogo não tem mensagens | decidir se o jogo terá mensagens entre jogadores |
| R-08 | Aluguel comercial: empresa pode ser inquilina? | 10 §29; `10a` H3 | Só pessoas alugam moradia | permitir, um inquilino por prédio |

| R-11 | Compra de emergência do hospital quando **nenhuma** loja vende comida | mandato 3.3 ("Mercado varejista"); ensaios de 2026-12-28 | Sem loja aberta, só um contrato do Município com uma fábrica alimenta os internados. Num país inteiro internado, isso levou de 1 a 2 dias; aceitando a Indústria, foi no mesmo dia | aceitar oferta da Indústria só nesse caso. Já existe como chave de ensaio (`hospital.emergency_wholesale`), desligada no jogo |

## C. Sem urgência

| Id | Decisão | Origem | Situação hoje | Recomendação do Dev |
|---|---|---|---|---|
| P-14 | Nutrição e Saúde: quem come só quando a Nutrição cai abaixo de 10 perde Saúde sempre | 04; ensaios | É balanceamento | manter 8 |
| R-09 | Quem sanciona leis enquanto só há Presidente provisório | mandato 5.3; PV-29 | Ninguém: a proposta espera um Presidente eleito | manter |
| R-10 | Estado dos documentos `03`, `06`, `11`, `19` e `25` (REVIEW) | `TASK.md` | As dependências de execução citadas neles foram implementadas | passar a FINAL — BOT TEST depois de R-01 |

## Divergências de documentação encontradas

- `11` diz que a lei de subsídio, o teto de preço e o imposto por cidade existem; a `D-14` os deixava fora por falta de sistema. Hoje os três sistemas existem e as leis estão no catálogo; IPTU, controle de aluguel e campanhas continuam fora.
- `19` §19.17 fala em ações "Suprimir" e de protesto; a implementação conta a presença, sem botão (PV-35).
- `19` §19.7.1 e §19.48 mandam o custo da milícia ao sumidouro, e o `02` manda a melhoria de empresa à União: as duas regras convivem, e a implementação seguiu cada documento.
- `19` cita que a milícia compra no Varejo; nenhum insumo militar tem canal de Varejo no `22`. Hoje ela só se abastece por Requisição Especial e produção própria.
