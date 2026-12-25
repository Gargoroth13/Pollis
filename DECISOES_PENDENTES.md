# Polis — Decisões pendentes do Game Director

Registro consolidado. Cada item bloqueia **somente** o escopo indicado. Decisão tomada: remover daqui e registrar em `CHANGELOG_DEV.md` e no documento de design. Este arquivo não é fonte de regra: propostas e recomendações abaixo **não** estão aprovadas, e um valor ausente continua `NULL` (efeito desligado ou ação recusada), nunca zero.

> D-01 a D-20 foram respondidas pelo GD em 2026-12-24 (ver `CHANGELOG_DEV.md`). Abaixo ficam só as lacunas que as próprias decisões deixaram, com o prefixo **P-**.

## A. Necessárias antes do Bot Test

| Id | Decisão | Origem | O que está parado | Recomendação do Dev |
|---|---|---|---|---|
| D-05 | Valores do cenário oficial: dinheiro por jogador, empresas, estoques, governos, crédito de serviço, tamanho do mundo | D-05 (B) | Cenário oficial | ver `docs/simulacoes/` |
| P-02 | Quem paga a alimentação hospitalar e quanto cabe ao paciente | D-20 | Comida no hospital (pronta, desligada) | Município paga; paciente paga até 50% do que tiver, nunca fica devendo |
| P-08 | Custo dos cursos universitários e quem recebe | 03 §17, §28 | Cobrança (hoje nada é cobrado) | R$ 3.000 por curso, ao Município da universidade |
| P-10 | Modelo de orçamento das escolas públicas | 03 §28 | Diretor e professores (prontos, desligados) | O Prefeito fixa um teto diário por escola |
| P-15 | Loja sem Vendedor: o Dono pode atender os clientes? | 02 §11.2, §16; medido nos ensaios | Nada parado, mas a comida fica na prateleira e o país para (`docs/simulacoes/2026-12-25-ensaios.md`) | o Dono atende com capacidade reduzida quando a loja não tem Vendedor contratado |
| P-16 | Cargo que vaga antes de alguém poder se candidatar (conta com 90 dias) | 06 §06.3; 11; risco R-BT-01 | Nada parado; no ensaio, 3 cargos ficaram vagos por 13 dias, sem nenhum candidato possível | a lei começa o cenário no mínimo permitido (30 dias), e o jogo a muda depois |

## B. Destravam um sistema

| Id | Decisão | Origem | O que está parado | Recomendação do Dev |
|---|---|---|---|---|
| P-01 | Destino da taxa de troca de produção | D-03 | Cobrança | União, como a melhoria de empresa |
| P-05 | Números da avaliação e regra de parte relacionada no leilão de terreno público | D-06 | `open_public_auction` recusado | aprovar a tabela `properties.params.VALUATION_*`; permitir parente com publicação |
| D-04a, D-04b | Materiais das obras: quantidades; quando ligar | D-04 | Consumo desligado | `design/10b` |
| D-07, D-08 | Números e fórmulas militares | D-07, D-08 | Treinamento, melhorias, ações e combate | `design/19a` |
| D-13a, D-13b | Ganho de skill por cargo; perda por inatividade | D-13 | Os dois desligados | `design/06a` |
| D-19a a D-19d | Juros e prazo; capacidade de dívida; conflito de interesse; bloqueios no atraso | D-19 | Emissão recusada | `design/09b` |

## C. Regras que faltam, sem urgência

| Id | Decisão | Origem | Situação hoje | Recomendação do Dev |
|---|---|---|---|---|
| P-03 | Proteção contra esvaziar a empresa antes de falir (vender barato a si mesmo) | 25 §25.3, §25.8 | Venda livre; a avaliação já ignora vendas entre relacionados | na inadimplência, proibir venda a parte relacionada abaixo de 75% da referência |
| P-04 | O Dono que renunciou ao salário pode voltar atrás? | D-11 | Não pode | permitir depois de 30 dias |
| P-06 | Qual cidade é a capital do país | D-15 | Capital do primeiro Estado | campo explícito do cenário |
| P-09 | Escola particular: fundação, conta, mensalidade, aluno expulso | 03 §6, §28 | Não existe | depois do Bot Test |
| P-11 | Como a qualidade da escola muda o aprendizado | 01 §1.3; 03 §8 | Fator neutro (1) | fator de 0,5 a 1,5, com 1 na qualidade 333 (escola 1★ cheia) |
| P-12 | Outros cursos, estrelas da escola, fim da fase escolar | 03 §14–16, §28 | Só os três cursos do 03 §18 | depois do Bot Test |
| P-14 | Nutrição e Saúde: quem come só quando a Nutrição cai abaixo de 10 perde Saúde sempre | 04; medido nos ensaios | Nada; é balanceamento | manter 8 por enquanto: com 6, o ensaio de 30 dias não melhorou |
| P-17 | O dinheiro privado vai para os governos e não volta (40% a 60% em 10 dias) | medido nos ensaios | Nada; é balanceamento | decidir depois de ligar hospital, escolas e obras, que são o caminho de volta |
| D-18b | O caixa da União precisa cobrir quantos dias de soldo para abrir vagas? | 19 §19.1.1 | 1 dia | 7 dias |

**Resolvida pelo próprio design:** P-07 (Construtora ligada ao governante). O `06` §06.23 já proíbe contrato público a empresa de quem ocupa cargo político; aplicado a obras e fornecimentos.

**`[PROV]` novos** (número de balanceamento, regra do GD de 2026-10-14, Q3; não pedem decisão, só calibração): Energia da ação administrativa (5), margem e prazo de obra pública, trabalhos dos prédios públicos, duração dos cursos (30 dias), valores do professor, mínimos da referência de mercado.
