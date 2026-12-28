# 09b — Limites dos títulos públicos (PROPOSTA)

Status: PROPOSTA (D-19). A emissão continua **recusada** (`PARAM_UNSPECIFIED`). O `09` §19-23 decidiu a estrutura; compra, pagamento, atraso e auditoria já existem. Simulação: `simulations/bonds.py`.

> **2026-12-27:** uso provisório autorizado pelo GD e implementado, com as diferenças registradas em PV-06 a PV-10 de `DECISOES_PROVISORIAS.md`.

| Tema | Proposta | Motivo |
|---|---|---|
| Juros máximos | 5% por 30 dias, simples, proporcionais ao prazo | acima disso a dívida vira transferência ao detentor |
| Prazo | 7 a 60 dias | a dívida não passa de dois mandatos |
| Capacidade de dívida | principal + juros em aberto ≤ 20% da receita de 30 dias; sem 30 dias de histórico, não emite | ver tabela |
| Limite por emissão | metade do limite livre, uma emissão por dia | evita esgotar o limite num ato |
| Fim de mandato | nos últimos 3 dias do mandato e com o cargo vago, não emite | não deixar conta de última hora |
| Conflito de interesse | quem ocupa cargo executivo ou legislativo, e empresas dele, não compra título de **nenhum** governo; quem emitiu não compra aquele título nem depois do mandato | impede o governante de pagar juros a si mesmo |
| Oferta | pública por 24 h antes de poder ser comprada | ninguém compra combinado no mesmo instante |
| Atraso | já implementado: paga o que houver, o resto vira dívida; não emite enquanto houver atraso. Acrescentar: não abre obra, contrato nem repasse voluntário | 09 §22, §24 |
| Troca de governo | a dívida é do governo, não da pessoa | 09 §19 |
| Transparência | já pública: emissor, comprador, juros, vencimento. Acrescentar dívida ÷ receita no painel do Governo | 09 §33 |

## Simulação (caixa de 10 dias de receita, gasto de 95% da receita, receita diária com 30% de variação, chance de crise de 20% por mês)

| Dívida ÷ receita de 30 dias | Atraso em 30 dias | Falta média quando atrasa |
|---|---|---|
| 10% | 0,1% | 12% |
| **20%** | **7,6%** | 16% |
| 30% | 24% | 25% |
| 50% | 99% | 31% |

Com limite de 20%, gastar 85% da receita derruba o atraso para 0,1%; gastar 100% sobe para 16%. O prazo (15 a 90 dias) muda pouco. Um governante que pudesse comprar o próprio título ao teto tiraria 1% da receita por mês com juros de 5%, e 4,6% com juros de 30%.

## Decisões pedidas

- **D-19a:** juros e prazo. **D-19b:** capacidade de dívida e limites de emissão. **D-19c:** conflito de interesse. **D-19d:** bloqueios durante o atraso. Só a e b destravam a emissão; c é recomendada junto.
