# Ensaios finais do terceiro mandato (28 de dezembro de 2026)

> **Errata de 2026-12-31:** estes ensaios mediram Bots com defeitos de comportamento que sozinhos causavam alta de preço e colapso, e o custo público está subestimado em 0,5% a 10%. Ficam como registro; não servem de base para balanceamento. Ver `2026-12-30-ensaios.md`.

São **experimentos**: nenhum valor daqui foi aprovado e nada disto é o Bot Test. Pedido: mandato de 2026-12-27, seção 9. Código: `36ae3a5`, salvo onde indicado. Dados de cada ensaio: `dados/ensaios-2026-12-28.json`.

## O que ficou claro

1. **O país sobrevive, mas empobrece.** 40 Bots viveram 90 dias inteiros e 100 Bots viveram 70, sem erro técnico, sem achado de auditoria e com no máximo 10 internados ao mesmo tempo. **Nenhum dos dois é sustentável** pelo critério dos relatórios: com 40 Bots há dias de crise (10% ou mais em apuro) desde o 45º, com pico de 25% no 76º; com 100, desde o 61º, com 10%. Nesse tempo o pão foi de R$ 16 para R$ 87 (40 Bots) e de R$ 16 para R$ 58 (100 Bots, dia 60), e o dinheiro mediano caiu de R$ 5.000 para R$ 76 e R$ 950.
2. **O dinheiro vai para os governos e não volta.** No dia 90 os governos tinham R$ 5,9 milhões; os jogadores, R$ 94 mil; as empresas, R$ 114 mil.
3. **O preço do pão sobe por causa da regra que escolhi na PV-03.** A referência sobe até 5% por dia e pode chegar a 4 vezes o preço-base, e a loja ainda pode cobrar 80% acima dela: o teto real é 7,2 vezes o preço-base (R$ 144).
4. **Baixar só o teto da referência piora.** Com 1,5 vez o preço-base, as lojas não cobriram o custo e fecharam perto do dia 29.
5. **O subsídio de 50% nos alimentos foi o que mais ajudou**, porque devolve dinheiro da União aos jogadores: ninguém internado e o maior dinheiro mediano entre as configurações de R$ 5.000 no dia 20.
6. **Perder toda a produção de comida é fatal.** Com 5 das 8 empresas falindo no dia 3, os estoques duraram até o dia 7 e 46 de 60 estavam internados no dia 12.

A evidência dos itens 4 e 5 é de **uma semente** cada. As três sementes da referência já variam bastante entre si (de R$ 508 a R$ 2.042 no dia 30), então diferenças pequenas na tabela não significam nada.

## Comparações

| Configuração (40 Bots) | Dias | Maior nº de internados | Pão no dia 10 | no dia 20 | no dia 30 | Dinheiro mediano no dia 10 | no dia 20 | no dia 30 |
|---|---|---|---|---|---|---|---|---|
| Referência, semente 1 (90 dias) | 90 | 1 até o dia 30; 10 nos 90 | R$ 20 | R$ 26 | R$ 36 | R$ 2.646 | R$ 688 | R$ 508 |
| Referência, semente 2 | 30 | 5 | R$ 20 | R$ 29 | R$ 34 | R$ 2.948 | R$ 2.255 | R$ 1.336 |
| Referência, semente 3 | 30 | 3 | R$ 20 | R$ 25 | R$ 33 | R$ 3.908 | R$ 2.739 | R$ 2.042 |
| R$ 1.000 por jogador | 23 | 4 | R$ 24 | R$ 32 | — | R$ 803 | R$ 304 | — |
| R$ 25.000 por jogador | 14 | 0 | R$ 18 | — | — | R$ 7.819 | — | — |
| Escola, modelo A (0,8 a 1,2) | 30 | 1 | R$ 19 | R$ 24 | R$ 39 | R$ 3.569 | R$ 2.874 | R$ 2.582 |
| Escola, modelo C (0,25 a 2) | 30 | 1 | R$ 21 | R$ 26 | R$ 36 | R$ 3.884 | R$ 3.022 | R$ 2.800 |
| Margem de alimentos: +20% em vez de +80% | 30 | 4 | R$ 21 | R$ 23 | R$ 27 | R$ 3.863 | R$ 2.055 | R$ 2.079 |
| Loja sem venda automática | 30 | 3 | R$ 20 | R$ 26 | R$ 36 | R$ 3.860 | R$ 2.553 | R$ 1.728 |
| Metade da capacidade administrativa | 30 | 4 | R$ 18 | R$ 21 | R$ 34 | R$ 3.511 | R$ 2.555 | R$ 1.904 |
| Imposto de venda e de renda em 30% | 30 | 8 | R$ 29 | R$ 55 | R$ 84 | R$ 2.912 | R$ 1.099 | R$ 316 |
| Município com R$ 1 milhão e pisos de 30% | 30 | 0 | R$ 20 | R$ 24 | R$ 31 | R$ 2.952 | R$ 1.140 | R$ 546 |
| Subsídio de 50% nos alimentos | 29 | 0 | R$ 18 | R$ 20 | — | R$ 4.678 | R$ 3.794 | — |
| 4 cidades em vez de 2 | 30 | 5 | R$ 17 | R$ 26 | R$ 39 | R$ 3.779 | R$ 1.712 | R$ 1.075 |
| Bots sem aprendizado | 30 | 2 | R$ 18 | R$ 29 | R$ 41 | R$ 3.806 | R$ 3.016 | R$ 2.822 |

Leituras possíveis, com a cautela acima:

- **Capital inicial:** R$ 1.000 põe gente em aperto no 11º dia. Com R$ 25 mil, os jogadores fundaram 36 empresas em 14 dias e gastaram dois terços do dinheiro. Os R$ 5.000 provisórios (PV-14) ficam no meio: ninguém consegue fundar empresa, e a comida das primeiras semanas está garantida.
- **Impostos em 30%** foram a pior configuração: o imposto entra no preço de cada etapa da cadeia do pão, e o preço dobrou em relação à referência.
- **Modelo da escola, venda automática, capacidade administrativa, número de cidades e aprendizado dos Bots** não mostraram efeito maior do que a diferença entre sementes. O país com Bots sem aprendizado não foi pior que a referência. Em 30 dias, com lojas pequenas, isso é esperado.

## Situações ruins, com 60 Bots por 12 dias

| O que aconteceu | Resultado |
|---|---|
| Dia 4: duas empresas de pão fecham e as lojas retiram toda a comida | Ninguém internado. As outras empresas cobriram a falta |
| Dia 3: renunciam o Presidente, o Governador e os dois Prefeitos | A economia seguiu normal, com o governo provisório. No dia 11, três dos quatro cargos ainda estavam vagos: as eleições não terminaram dentro do ensaio |
| Dia 3: cinco das oito empresas quebram | Colapso no dia 9 |
| Dia 3: os Municípios perdem 95% do caixa | No máximo 1 internado; o caixa voltou a crescer com repasses |

Dois desses ensaios têm achados de auditoria causados pelo próprio choque, que mexe no banco por fora das regras: a idade das contas (20) e o repasse da cidade para a União (4).

## Populações

| Bots | Duração alcançada | Decisões | Decisões/s em 1 processo | P95 | Erros | Achados |
|---|---|---|---|---|---|---|
| 40 | 90,0 dias (pedidos 90 dias) | 187.665 | 46,8 | 41 ms | 0 | 0 |
| 100 | 70,2 dias (pedidos 180) | 377.281 | 52,4 | 41 ms | 0 | 0 |
| 250 | 7,3 dias (pedidos 180) | 99.748 | 41,5 | 52 ms | 0 | 0 |
| 500 | 4,2 dias (conforme a máquina) | 112.909 | 47,0 | 47 ms | 0 | 0 |
| 1.000 | 2,5 dias (conforme a máquina) | 127.674 | 52,4 | 43 ms | 0 | 0 |

O mandato pedia 180 dias com 100 e 250 Bots. Não foi possível nesta máquina de 2 núcleos: cada dia de jogo custa cerca de 5.400 decisões com 100 Bots, e os ensaios ganharam um limite de tempo real para que todos coubessem na sessão. O mais longo com 100 Bots levou 2 horas. O ensaio de 1.000 Bots rodou no código `c44d676`, anterior às últimas correções dos Bots.

## Defeitos que os ensaios revelaram

Foram precisas várias rodadas. Cada uma parou num defeito, corrigido antes da seguinte; por isso os ensaios das rodadas anteriores **não** entram nas tabelas.

| O que se via | Causa | Tipo |
|---|---|---|
| Lojas com caixa e sem pão no dia 13 | Todo o dinheiro preso em ordens de compra de produtos que ninguém fabrica | Bot |
| Dono com fome estudava o dia todo | Ações sem alvo ocupavam a vez do que a situação pedia | Bot |
| 17 de 40 jogadores sem dinheiro no dia 5 | Fundaram milícias com toda a poupança | Bot |
| A única padaria virou fábrica de cimento com 497 pães no estoque | Armazém cheio era lido como empresa parada | Bot |
| Contrato do hospital nunca entregava | O pão prometido estava preso nos anúncios da própria padaria | Bot |
| O Prefeito via "nada a repor" com 40 internados | A procura só contava quem tinha sido servido | **Jogo** |
| 40 de 40 internados por mais de 30 dias, com 486 pães à venda | A compra de emergência só olhava o anúncio mais barato, que tinha 1 unidade | **Jogo** |
| Trabalhar na obra quebrava | Usava material já anunciado no Mercado | **Jogo** |
| Presidência provisória aberta ao lado do Presidente | Só terminava no passo seguinte do calendário | **Jogo** |

Conferi a correção do hospital no próprio mundo travado: retomado do dia 89, todos voltaram a ser alimentados em até dois dias.

## Limites

- Uma semente por comparação, 30 dias e 40 Bots, com uma empresa só por etapa da comida: qualquer decisão de um Dono pesa muito.
- No ensaio longo de 100 Bots, metade das ações foi Lazer (39%) e Treinar (12%). Com R$ 5.000, quase ninguém funda empresa.
- Ninguém produziu Materiais escolares nos dois ensaios longos, e o de 100 Bots teve uma única ação militar. Esses sistemas têm testes, mas pouco uso nos ensaios.
- Eleições com contas de idade normal começam a aparecer: 15 candidaturas e 282 votos em 70 dias, com 100 Bots.

## Como repetir

```bash
python manage.py bot_rehearsal --disk --bots 40 --days 90 --seed 1 --build '{"min_companies":1,"states":1,"cities_per_state":2}' --out r.json
python manage.py bot_rehearsal --disk --bots 40 --days 30 --seed 1 --build '{"min_companies":1,"states":1,"cities_per_state":2}' --laws '{"sector_subsidy:food":{"percent":50}}' --out s.json
python manage.py bot_rehearsal --disk --bots 40 --days 30 --seed 1 --build '{"min_companies":1,"states":1,"cities_per_state":2}' --numbers '{"reference_ceiling":1.5}' --out t.json
python manage.py bot_rehearsal --disk --bots 100 --days 180 --seed 1 --build '{"states":2,"cities_per_state":2,"forces":true,"material_companies":1,"builder_companies":1}' --out c.json
```

Os parâmetros exatos de cada ensaio estão no arquivo de dados.
