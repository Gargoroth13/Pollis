# Polis — Registro de decisões provisórias

Tudo o que foi implementado e integrado sob a autorização provisória do Game Director de 2026-12-27 (`docs/mandatos/2026-12-27-terceiro-mandato.md`) e que **ainda não é decisão definitiva**. Cada item pode ser aprovado, modificado ou rejeitado sozinho: a resposta pode ser só o código e a escolha (ex.: "PV-08: aprovar; PV-11: margem de alimentos 60%").

Como ler: **regra do GD** é o que o mandato aprovou (não está em discussão aqui); **escolha do Dev** é o que falta confirmar. "Onde muda" diz o arquivo do número. Os números também saem em `manage.py list_provisional`.

| Situação | Significado |
|---|---|
| PROVISÓRIA | em vigor no jogo, aguardando o GD |
| APROVADA / MODIFICADA / REJEITADA | preencher quando o GD responder, com a data |

---

## A. Empresas e comércio

### PV-01 · Capacidade automática da loja — PROVISÓRIA
- **Origem:** P-15; mandato 2.1. **Regra do GD:** a loja vende um pouco sozinha, cresce com as estrelas, Vendedor continua valendo muito mais.
- **Escolha do Dev:** 5 unidades por dia por estrela (5, 10, 15, 20, 25). Um Vendedor iniciante faz 50 por dia; a loja sozinha, 10% disso por estrela.
- **Onde muda:** `companies/params.py` → `AUTOMATIC_SALES_PER_STAR`. **Afeta:** Varejo, pesquisa do Mercado, hospital (compra de emergência), Bots.
- **Consequência:** uma cidade sem Vendedores não para, mas passa fome se depender só disso.

### PV-02 · Município onde a empresa opera — PROVISÓRIA
- **Origem:** P-01; mandato 2.3. **Regra do GD:** a taxa de 1% vai ao Município onde a empresa opera.
- **Escolha do Dev:** é a cidade do lote em que a empresa está localizada; sem lote, a cidade onde o Dono reside.
- **Onde muda:** `properties/sites.py` → `company_city`. **Afeta:** taxa de troca de produção, escolas particulares.

### PV-03 · Referência dinâmica de preço — PROVISÓRIA
- **Origem:** P-03; mandato 2.4. **Regra do GD:** preço-base preservado; referência que responde a vendas concluídas, volume, histórico, diversidade, oferta, estoque e ordens; proteções contra manipulação.
- **Escolha do Dev:** um passo por dia; mediana ponderada das vendas de 7 dias; confiança pelo volume (50 unidades = plena; menos de 5 = nenhuma), por 3 compradores e por 2 vendedores (um só vale metade); pressão de oferta e procura de até 5% por dia; variação máxima de 5% por dia; faixa de 25% a 400% do preço-base; sem mercado, volta 2% por dia ao preço-base. Partes do mesmo Dono e negócios circulares têm influência **zero**; um par comprador-vendedor pesa no máximo 25%.
- **Onde muda:** `market/params.py`; fórmula e motivos em `market/pricing.py`. **Afeta:** Mercado, contratos, compras públicas, Bots, páginas.
- **Consequência:** ninguém muda a referência em mais de 5% num dia, nem sozinho.

### PV-04 · Quando o limite de preço vale — PROVISÓRIA
- **Origem:** mandato 2.4 (contratos legítimos preservados; regimes especiais explícitos).
- **Escolha do Dev:** vale quando alguém **fixa** um preço (anúncio, ordem de compra, proposta e aceite de contrato). O que foi fixado dentro dos limites segue valendo depois que eles andam. Leilão de liquidação fica fora dos limites e fora da referência. Compra de governo respeita os dois tetos (o dela e este). Empresa inadimplente não vende abaixo da referência a outra do mesmo Dono.
- **Onde muda:** `market/pricing.py` → `price_refusal`, `stripping_refusal`.

### PV-05 · Margens de preço e faixas constitucionais — PROVISÓRIA
- **Origem:** mandato 2.5. **Regra do GD:** margens por categoria e por produto, a do produto prevalece, podem ser assimétricas, o Legislativo não elimina os limites.
- **Escolha do Dev:** padrão −50%/+80% alimentos, −50%/+100% materiais, equipamentos e militares, −50%/+150% duráveis. Faixa que a lei pode usar: 10% a 90% para baixo, 10% a 300% para cima. O teto de preço por produto (design 11) corta por cima e não desce abaixo de 25% do preço-base.
- **Onde muda:** `market/params.py` → `PRICE_MARGINS`, `*_MARGIN_RANGE`, `CEILING_MIN_SHARE`. **Afeta:** Leis, Mercado, contratos.

## B. Economia pública

### PV-06 · Limite de endividamento — PROVISÓRIA
- **Origem:** D-19b; mandato 6.4; `design/09b`. **Regra do GD:** média de 90 dias, capacidade de pagamento, despesas obrigatórias, dívidas, compromissos futuros, lei; tratamento determinístico para governo novo.
- **Escolha do Dev:** o menor entre 20% da receita de 30 dias (lei: 0% a 30%) e o que sobra da receita depois de folhas, juros, multas e contratos dos próximos 30 dias; menos títulos em aberto e contas vencidas. Dias sem histórico contam como receita zero.
- **Onde muda:** `budget/params.py`, `budget/debt.py`. **Consequência:** governo novo começa quase sem crédito e ganha limite aos poucos.

### PV-07 · Juros, prazo e oferta dos títulos — PROVISÓRIA
- **Origem:** D-19a; mandato 6.5; `design/09b`.
- **Escolha do Dev:** juros de até 5% por 30 dias (lei: 0% a 10%), prazo de 7 a 60 dias (lei: até 90), oferta pública por 24 horas antes de poder ser comprada. **Não** adotei, do `09b`: uma emissão por dia, metade do limite por emissão e proibição nos últimos 3 dias de mandato; a responsabilidade por mandato (PV-09) cobre isso sem travar.

### PV-08 · Inadimplência pública — PROVISÓRIA
- **Origem:** D-19d; mandato 6.2.
- **Escolha do Dev:** começa com título vencido sem pagar ou qualquer conta aberta há 3 dias. Bloqueia título novo, obra nova, repasse voluntário e vaga militar. Folhas, saúde e escola seguem. Vira notícia uma vez por episódio. Nenhuma demissão automática: o `09` §25 diz que o orçamento só fornece o indicador.
- **Onde muda:** `budget/params.py` → `DEFAULT_GRACE_DAYS`; `budget/debt.py`.

### PV-09 · Responsabilidade fiscal — PROVISÓRIA
- **Origem:** mandato 6.3. **Escolha do Dev:** cada episódio guarda quem contratou os títulos vencidos (e quanto) e quem governava quando estourou, em campos separados e públicos, para sempre.

### PV-10 · Governante e títulos — PROVISÓRIA
- **Origem:** D-19c; mandato 6.1. **Regra do GD:** quem governa não compra título do próprio governo; empresas dele não são barradas automaticamente.
- **Escolha do Dev:** vale para o cargo executivo em exercício. Quem emitiu e já saiu pode comprar, e a página mostra "comprado por quem emitiu".

## C. Imóveis e geografia

### PV-11 · Capital do país — PROVISÓRIA
- **Origem:** P-06. **Escolha do Dev:** é a capital de um Estado, escolhida no cenário (`national_capital_state_index`, padrão 0). Mundo antigo sem o campo: a capital do primeiro Estado, como era.

### PV-12 · Leilão de terreno público — PROVISÓRIA
- **Origem:** P-05; mandato §4. **Regra do GD:** avaliação pelos `VALUATION_*`, publicidade, e o governante responsável não participa em benefício próprio.
- **Escolha do Dev:** "governante responsável" = quem abriu o leilão e quem é o Prefeito agora; não dão lance como pessoa **nem por empresa de que são Donos**. Quem trabalha em empresa deles participa, e o resultado publica a ligação.
- **Onde muda:** `properties/public_land.py`; números em `properties/params.py`.

## D. Militar

### PV-13 · Sete dias de soldo — PROVISÓRIA
- **Origem:** D-18b; mandato §4. **Escolha do Dev:** o caixa livre da União, menos o que vence nesses 7 dias (contas, títulos, contratos), precisa cobrir 7 dias de soldo da tropa inteira já com as vagas.
- **Onde muda:** `military/params.py` → `VACANCY_PAY_DAYS`.

## E. Cenário de desenvolvimento

### PV-14 · R$ 5.000 por jogador — PROVISÓRIA (valor dado pelo GD)
- **Origem:** mandato parte 1. Padrão de `bots/experiments.py`; dotação de empresa é separada e auditável; outros valores continuam pelo parâmetro `player_reais`.

## F. Saúde pública

### PV-15 · Coparticipação e quem paga — PROVISÓRIA
- **Origem:** P-02; mandato 3.1 e 3.2. **Regra do GD:** Prefeito fixa de 0% a 50%; o paciente paga só o que tem; sem dívida pessoal; Estado e depois União assumem, e o Município fica devendo a eles.
- **Escolha do Dev:** enquanto o Prefeito não decide, 0%. A troca de pagador é por refeição inteira: se o caixa do Município não alcança a compra, o Estado paga tudo. A dívida (`REIMBURSEMENT`) é quitada pelo caixa do Município na virada do dia, da mais antiga para a mais nova.
- **Onde muda:** `hospital/params.py`, `hospital/services.py`.

### PV-16 · Estoque, capacidade e reserva — PROVISÓRIA
- **Origem:** mandato 3.3 e 3.4. **Escolha do Dev:** o estoque do hospital é o estoque público do Município, com o custo médio de cada unidade. Capacidade: 200 unidades, mais 1.000 por hospital público construído. Reserva desejada de 0 a 30 dias (3 enquanto o Prefeito não decide), recusada se não couber. A reserva é uma **meta visível**: ninguém compra sozinho pelo Prefeito. Refeição sai do estoque; faltando, compra de emergência no Varejo na hora.
- **Consequência:** contrato que entrega além da capacidade falha por culpa do Município.

### PV-17 · Benefício de QoL da saúde — PROVISÓRIA
- **Origem:** mandato 3.1 e 3.2. **Escolha do Dev:** até +0,10 de QoL Base para quem mora na cidade (o melhor apartamento dá +0,40), vezes a parte do custo que o Município pagou de fato, vezes a parte dos internados que foi atendida, nos últimos 7 dias. Ninguém atendido = sem benefício. Dívida por adiantamento em aberto = zero.
- **Consequência:** uma cidade sem internados não ganha o bônus. Alternativa: contar também o gasto com reserva.
