# 10b — Materiais das obras (PROPOSTA)

Status: PROPOSTA (D-04). O motor já existe e está desligado (`CONSTRUCTION_CONSUMES_MATERIALS = False`). O GD aprovou que obras consumam materiais; as quantidades abaixo não estão aprovadas.

> **2026-12-27:** uso provisório autorizado pelo GD e implementado, com as diferenças registradas em PV-33 de `DECISOES_PROVISORIAS.md`.

## Regra

- A obra retira do estoque da Construtora, a cada Trabalho, a parte proporcional ao progresso: depois de cada Trabalho, o total consumido é `⌈total × progresso⌉`. A soma fecha exata com qualquer eficiência.
- Sem material a obra para antes de gastar Energia. O que já foi consumido não volta se a obra for cancelada.
- Quem compra é a Construtora (Mercado, ordens de compra ou contrato de fornecimento). O preço da obra privada continua livre; o teto da obra pública (10 §19) passa a somar o preço-base dos materiais.

## Quantidades (1 unidade de cada material por 10 Trabalhos)

| Obra | Trabalhos | Materiais | Preço-base dos materiais | Trabalho extra na cadeia |
|---|---|---|---|---|
| Baixa densidade simples; Comercial 1 | 50 | 5 Cimento, 5 Madeira | R$ 175 | 20 |
| Comercial 2; Administrativo público | 100 | 10 Cimento, 10 Madeira | R$ 350 | 40 |
| Industrial; Escola pública | 200 | 20 Cimento, 20 Madeira | R$ 700 | 80 |
| Comercial 3 | 200 | 20 Cimento, 20 Aço, 20 Madeira | R$ 1.300 | 140 |
| Alta densidade simples; Hospital público | 400 | 40 Cimento, 40 Aço, 40 Madeira | R$ 2.600 | 280 |
| Baixa densidade luxo | 100 | 10 Materiais de Construção | R$ 1.000 | 100 |
| Comercial 4 | 400 | 40 Materiais de Construção | R$ 4.000 | 400 |
| Alta densidade luxo | 600 | 60 Materiais de Construção | R$ 6.000 | 600 |
| Comercial 5 | 800 | 80 Materiais de Construção | R$ 8.000 | 800 |

## Dependência circular: existe nas opções mais simples

| Tabela | Resultado |
|---|---|
| Toda obra usa Materiais de Construção | **trava o jogo**: o produto é de Indústria 3★, que precisa do prédio Industrial e do Comercial 2 |
| Aço já no Comercial 2 e no Industrial | **trava o jogo**: o Aço é de Indústria 2★, que precisa desses dois prédios |
| **Tabela proposta** | sem ciclo: Cimento e Madeira saem de empresas de 1★ |

Verificado por código contra o catálogo e as exigências em vigor (`simulations/materials.py`, com teste): se uma receita ou estrela mudar e criar um ciclo, o teste falha.

## Efeito econômico

A obra passa a custar entre 1,4 e 2 vezes o trabalho atual. É a primeira demanda grande por Cimento, Aço e Vidro. Risco: nos primeiros dias não há Matriz de Pedra, Areia e Ferro em número suficiente e as obras param. Mitigação possível: ligar o consumo só quando houver oferta, ou incluir essas empresas no cenário.

## Decisão pedida

- **D-04a:** quantidades. **D-04b:** quando ligar (desde o início ou depois de a cadeia existir).
