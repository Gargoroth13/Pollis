# Polis — Registro de decisões provisórias

Tudo o que foi implementado e integrado sob a autorização provisória do Game Director de 2026-12-27 (`docs/mandatos/2026-12-27-terceiro-mandato.md`) e que **ainda não é decisão definitiva**. Cada item pode ser aprovado, modificado ou rejeitado sozinho: a resposta pode ser só o código e a escolha (ex.: "PV-08: aprovar; PV-11: margem de alimentos 60%").

Como ler: **regra do GD** é o que o mandato aprovou (não está em discussão aqui); **escolha do Dev** é o que falta confirmar. "Onde muda" diz o arquivo do número. Todos os números, de todos os sistemas, saem em `manage.py provisional_values` (ou só de um: `provisional_values military`).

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
- **Medido (2026-12-28):** o mercado inteiro muda. Em 90 dias com 40 Bots, o pão foi de R$ 16 a mais de R$ 100: a referência segue as vendas, as vendas ficam acima dela por causa da margem, e o ciclo só para em 4 vezes o preço-base (7,2 com a margem de +80%). Recomendo rever junto com a PV-05 e a PV-41. **Alternativas:** teto de 2 a 2,5 vezes o preço-base **com** subsídio de alimentos ligado (só o teto de 1,5, sem subsídio, fechou as lojas no 29º dia); ou margem de alimentos de +20%, que segurou o preço em R$ 27 no dia 30. Nenhuma das combinações foi testada com mais de uma semente.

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
- **Corrigido (2026-12-28):** a reserva desejada conta também quem ficou sem ser servido, e a compra de emergência procura a oferta mais barata que cobre a refeição inteira, não só a mais barata de todas.

### PV-17 · Benefício de QoL da saúde — PROVISÓRIA
- **Origem:** mandato 3.1 e 3.2. **Escolha do Dev:** até +0,10 de QoL Base para quem mora na cidade (o melhor apartamento dá +0,40), vezes a parte do custo que o Município pagou de fato, vezes a parte dos internados que foi atendida, nos últimos 7 dias. Ninguém atendido = sem benefício. Dívida por adiantamento em aberto = zero.
- **Consequência:** uma cidade sem internados não ganha o bônus. Alternativa: contar também o gasto com reserva.

## G. Educação

### PV-18 · Orçamento de 30 dias por escola — PROVISÓRIA
- **Origem:** P-10; mandato 4.1. **Regra do GD:** o Prefeito fixa o de cada escola, ciclo de 30 dias, sem relação automática com alunos; salário do Diretor é do Prefeito, o resto é do Diretor.
- **Escolha do Dev:** cobre salários e materiais. Sem decisão nova, o valor se repete; o que sobra não acumula. Esgotado, a escola não contrata, não compra e **ninguém trabalha nela** até o ciclo seguinte ou um aumento: nenhum salário nasce sem cobertura. A soma das escolas respeita a linha de Educação do plano municipal.
- **Onde muda:** `schools/staff.py`. **Alternativa:** deixar virar dívida do Município.

### PV-19 · Preço dos cursos — PROVISÓRIA
- **Origem:** P-08; mandato 4.2. **Escolha do Dev:** padrão de R$ 3.000 (Medicina, Engenharia, Direito), R$ 2.000 (Economia, Arquitetura), R$ 1.500 (Administração) e R$ 1.000 (Pedagogia). Lei nacional: piso 0 (até R$ 1.000) e teto R$ 5.000 (de R$ 1.000 a R$ 20.000). Paga uma vez, na cidade onde o aluno está; retomar não custa.
- **Onde muda:** `schools/params.py`.

### PV-20 · Requisitos das quatro graduações novas — PROVISÓRIA
- **Origem:** P-12; mandato 4.5. **Escolha do Dev:** Pedagogia: Inteligência 50 e Carisma 50. Administração: 75 e 50. Economia: Inteligência 100. Arquitetura: Inteligência 75 e Físico 50. Todas com 30 dias, como as três existentes.
- **Por quê:** sem Pedagogia não há professor nem Diretor; precisa ser a mais acessível.

### PV-21 · O que cada diploma faz — PROVISÓRIA
- **Regra do GD:** 4.5 e 4.7. **Escolha do Dev:** Dono formado em Administração (ou em Economia, na Financeira) administra 25% mais gente. Cada Trabalhar de um Administrador soma 0,5 funcionário à capacidade administrativa do dia; de um Economista, 1, só na Financeira. Limite de vagas por estrela igual ao de Engenheiro e Advogado.
- **Onde muda:** `companies/params.py` → `OWNER_DIPLOMA_CAPACITY`, `*_CAPACITY_PER_WORK`.

### PV-22 · Obra de alto padrão e arquiteto — PROVISÓRIA
- **Escolha do Dev:** "alto padrão" são as duas residenciais de luxo. O arquiteto contratado assina todas as obras e trabalha nelas. O autônomo recebe um honorário por obra, reservado no aceite e pago quando a obra começa, com imposto de renda. Natureza nova no registro monetário: `professional_fee`.
- **Onde muda:** `companies/params.py` → `ARCHITECT_PROJECTS`; `companies/architects.py`.

### PV-23 · Administradores de empresa — PROVISÓRIA
- **Regra do GD:** 4.7: permissões separadas, limite, histórico, revogação. **Escolha do Dev:** só recebe poderes quem ocupa o cargo de Administrador **na própria empresa** (com diploma de Administração); sair do cargo encerra tudo na hora. O limite é por dia e cobre compras, ordens, honorários e contratos (pelo valor inteiro). Abrir vaga exige os poderes de contratar **e** de definir salários. Romper contrato, empréstimo e aluguel são só do Dono.
- **Onde muda:** `companies/delegation.py`.

### PV-24 · Escola particular — PROVISÓRIA
- **Origem:** P-09; mandato 4.3. **Escolha do Dev:** é um tipo novo de empresa, custa R$ 40.000 (igual à Matriz), nasce no bairro onde o fundador está, com 1★. A mensalidade é diária, com imposto de venda; o primeiro dia é pago na matrícula; quem não paga é transferido na mesma virada. Teto da mensalidade por lei, sem valor até alguém propor. Destino do aluno: pública com vaga no bairro, depois na cidade, no estado e no país; se todas estiverem cheias, a de origem do bairro.
- **Onde muda:** `schools/private.py`, `companies/constants.py` (custo).

### PV-25 · Efeito da escola no aprendizado — PROVISÓRIA (modelo B dado pelo GD)
- **Origem:** P-11; mandato 4.4. **Escolha do Dev:** reta em dois trechos: qualidade 0 = mínimo; 333 (escola 1★ cheia de materiais) = 1; 1.667 (5★ cheia) = máximo. Comparar com `schools.learning_model`.
- **Consequência:** no começo as escolas não têm material, e estudar rende metade. Alguém precisa produzir e comprar Materiais escolares.

### PV-26 · Fim da fase escolar — PROVISÓRIA
- **Origem:** 03 §16; mandato 4.10. **Escolha do Dev:** 60 dias de idade da conta (simulações: `schools.phase_days`). Depois dela, sem curso, estudar por conta própria rende metade e continua possível.
- **Alternativa:** impedir Estudar sem curso.

### PV-27 · Ampliação da escola — PROVISÓRIA
- **Origem:** mandato 4.9. **Escolha do Dev:** média de 7 dias de pelo menos 60% da qualidade que a estrela atual permite; obra de 100, 200, 400 e 800 trabalhos, por Construtora de 1★ a 4★; pública paga até o preço-teto das obras, particular paga o que quiser. Só o Dono abre a da particular. Concluir uma obra pública de escola abre uma escola pública nova no bairro.
- **Onde muda:** `schools/params.py` → `QUALITY_SHARE`; `companies/params.py` → `school_expansion_*`.

## H. Política

### PV-28 · O que é essencial para o administrador provisório — PROVISÓRIA
- **Regra do GD:** mandato 5.2: Governador responde pelo Município vago, Presidente pelo Estado; último orçamento continua; poderes limitados.
- **Escolha do Dev:** essencial é comprar comida para o hospital, levar material às escolas e assinar compra pública de alimento ou material escolar. Fica de fora: obra, ampliação, orçamento novo, preço, política, repasse, título. Município vago em Estado também vago: o Presidente.
- **Onde muda:** quem chama `authority_refusal(..., essential=True)`; `politics/provisional.py`.

### PV-29 · Presidência provisória — PROVISÓRIA
- **Regra do GD:** mandato 5.3 e 5.4. **Escolha do Dev:** cada Deputado vota uma vez; decide a maioria absoluta dos que estão no cargo ou, passado 1 dia, o mais votado; empate ou silêncio vão a sorteio com semente registrada. O escolhido continua Deputado, não ganha salário de Presidente nem experiência, e tem só poderes essenciais. A eleição extraordinária corre ao mesmo tempo.
- **Alternativa:** dar a ele também a sanção de leis (hoje ninguém sanciona até haver Presidente).

### PV-30 · Perda do cargo por inatividade — PROVISÓRIA (prazo e avisos dados pelo GD)
- **Regra do GD:** mandato 5.5: 7 dias, avisos no 3º e no 5º, quem joga e não deve nada permanece.
- **Escolha do Dev:** conta como ato o que mudou alguma coisa no governo; a mesma decisão repetida em 7 dias conta uma vez. Obrigações: Prefeito confirma o orçamento até 7 dias depois do início do ciclo; Deputado vota as propostas em votação; Presidente sanciona ou veta. Governador não tem obrigação com prazo.
- **Onde muda:** `politics/activity.py`, `politics/params.py`.

### PV-31 · Ganho diário de skill por cargo — PROVISÓRIA
- **Origem:** P-05 (D-13a); mandato 5.6; `design/06a`. **Escolha do Dev:** Inteligência e Carisma, por dia: Presidente 3,0; Governador 2,0; Prefeito 1,5; Deputado 1,0. Não depende de QoL, escola nem número de atos.
- **Onde muda:** `politics/params.py` → `DAILY_SKILL_GAIN`.

### PV-32 · Cidadãos anteriores ao dia zero — PROVISÓRIA
- **Origem:** P-16; mandato 5.1. **Escolha do Dev:** 60% dos Bots do dia zero já viviam no país, com contas de 1 a 360 dias (quem ocupa cargo tem sempre a idade exigida). Skills: de 1 a 5 pontos por dia de fase escolar e de 0 a 2 depois. 30% dos adultos têm um diploma; 10% dos políticos com idade para isso já foram Prefeitos. Não ganham dinheiro, imóvel, empresa nem especialização. Quem entra depois da partida é jogador novo.
- **Auditoria:** registro único em `CitizenHistory`; `bots/audit.py` acusa idade, diploma ou mandato sem registro.
- **Onde muda:** `bots/citizens.py`; por ensaio, `established_percent` e `max_account_days`.

## I. Construção

### PV-33 · Materiais das obras — PROVISÓRIA (quantidades de `design/10b` aprovadas provisoriamente pelo GD)
- **Origem:** D-04a, D-04b; mandato seção 4. **Regra do GD:** consumo ligado, proporcional ao progresso, com conservação e arredondamento determinístico.
- **Escolha do Dev:** a conta de materiais é congelada quando a obra começa; o total retirado é sempre ⌈total × progresso⌉. Faltando material, a obra anda só até onde o estoque cobre e para antes de gastar Energia. Obra cancelada não devolve material. Ampliação de escola usa a mesma tabela: 2★ Cimento e Madeira; 3★ soma Aço; 4★ e 5★ Materiais de Construção.
- **Preço-teto da obra pública:** passa a somar os materiais ao preço de referência do Mercado.
- **Verificado:** sem ciclo (`simulations/materials.py`, com teste contra o catálogo em vigor).
- **Consequência:** sem Matriz de Pedra, Areia e Madeira e Indústria de Cimento, nenhuma obra anda. A Construtora só pode comprar o que as obras da estrela dela usam.
- **Onde muda:** `companies/params.py` → `CONSTRUCTION_MATERIALS_PER_10_WORKS`.

## J. Militar (números de `design/19a`, uso provisório autorizado pelo GD)

### PV-34 · Fórmulas de combate — PROVISÓRIA
- **Origem:** D-08; mandato seção 4; `19a` §1. Poder Humano, coberturas, QoL, prontidão, sorte (desvio 0,35), Controle, baixas de 3% a 25% por dia, kits que evitam até metade, 6 a 24 horas de hospital.
- **Escolha do Dev:** cobertura literal (sem arma ou sem armadura, poder zero), como a proposta recomendava. A semente de cada dia fica registrada e a auditoria refaz a conta. Na derrota por prazo, os milicianos presentes são internados até 6 horas, conforme o quanto faltou para o objetivo.
- **Consequência:** quem tem Físico 0 não luta: um grupo de recém-chegados não toma nem uma cidade vazia pela violência.
- **Onde muda:** `military/params.py`, `military/formulas.py`.

### PV-35 · Ação, prazo e descanso — PROVISÓRIA
- **Origem:** D-07; `19a` §2: 3 a 10 dias pela arrecadação de 30 dias; 50 pontos por dia de prazo; Sede do Governo × 1,5; Supressão começa em 50.
- **Escolha do Dev:** uma ação por cidade de cada vez (o imposto retido precisa ter um dono só). Presença conta sozinha: não há botão "Suprimir" nem "Protestar". O descanso de 7 dias vale depois de **qualquer** ação, não só da reprimida. Sem ninguém comprometido na virada do dia, a ação acaba. O líder pode desistir.
- **Alternativa:** descanso só depois de derrota ou repressão, como o 19 escreve para a pacífica.

### PV-36 · Comando e alcance — PROVISÓRIA
- **Origem:** 19.2, 19.3, 19.13. **Escolha do Dev:** Capitão mobiliza a própria cidade; General, o Estado, quando o Capitão pede reforço ou o posto está vago; Marechal, o país, quando o General pede ou o posto está vago. O oficial diz quantos; vão os de maior Físico. Saúde mínima 60. Transporte pago pela União. Militar mobilizado não pode deixar o Exército no meio da ação. Sem Marechal, General nem Capitão, ninguém responde.

### PV-37 · Estrutura da milícia e custos — PROVISÓRIA
- **Origem:** `19a` §3: fundar R$ 5.000; Sede, Arsenal e Logística de 1 a 5, com melhorias de R$ 2.500, R$ 10.000, R$ 40.000 e R$ 160.000. **Escolha do Dev:** fundação e melhorias saem da economia (sumidouro), como o 19.48 já previa. Milícia do cenário nasce com a Sede que comporta os membros.

### PV-38 · Produção e Requisição Especial — PROVISÓRIA
- **Origem:** 19.10, 19.11. **Escolha do Dev:** o membro produz com a mesma conta das empresas, usando Físico. A requisição expira em 3 dias; entrega em 1 dia; os limites de preço do Mercado valem; imposto de venda na entrega. O dinheiro fica reservado ao abrir e retido ao fechar.
- **Parcial:** o 19.11 prevê conversa entre as partes na página da negociação; não existe chat no jogo ainda.

### PV-39 · Treinamento, investimento e prontidão — PROVISÓRIA
- **Origem:** 19.1.2, 19.4, 19.5; `19a` §1 e §3. **Escolha do Dev:** "investimento" é o que a União gastou com o Exército nos últimos 30 dias por militar, sem contar soldo (na prática, equipamento comprado). R$ 25 por militar e dia rende 1; a faixa é de 0,5 a 1,5. O mesmo número acelera a recuperação da prontidão (2 pontos por dia). Nenhum dinheiro é consumido por fora de uma compra real.
- **Alternativa:** uma verba de treinamento própria, paga a alguém (hoje não há a quem).

### PV-40 · Imposto por cidade — PROVISÓRIA
- **Origem:** 09 §45.5; 19.16. O imposto de vendas e o de salário passaram a ser atribuídos à cidade onde a empresa opera (antes, a nenhuma). Só muda o destino durante uma ação de milícia; fora dela tudo continua indo à União.

## K. Circulação do dinheiro público

### PV-41 · Subsídio setorial — PROVISÓRIA
- **Origem:** 11 §11.1 (0% a 75%, padrão 0%) e 09 §29; P-17 pede caminhos de volta para o dinheiro público. A D-14 mantinha a lei fora do catálogo **porque o sistema não existia**: agora existe. Enquanto a Câmara não aprovar um percentual, nada muda.
- **Escolha do Dev:** uma lei por categoria (alimentos, materiais, equipamentos, duráveis). Vale só na compra de um jogador no Varejo: a União transfere a parte dela ao comprador, e a loja vende pelo preço cheio. Não vale para o Dono comprando da própria loja, nem acima do preço de referência, nem sem caixa livre, nem com a União inadimplente. Encomendas (ordens de compra) ficam de fora.
- **Onde muda:** `market/subsidy.py`. **Alternativa:** estender a compras entre empresas.
- **Medido (2026-12-28):** com 50% nos alimentos desde o começo, 40 Bots passaram 29 dias sem ninguém internado, com o pão a R$ 20 no 20º dia (R$ 25 a R$ 29 sem subsídio) e dinheiro mediano de R$ 3.794 (R$ 688 a R$ 2.739 sem subsídio). Uma semente só.

## L. Quarto mandato (2026-12-30): sistemas que faltavam

### PV-42 · IPTU — PROVISÓRIA, DESLIGADO
- **Origem:** R-04; 11 §11.3 (0% a 50% ao ano, padrão 1%); 09 §45 (a receita é da cidade do imóvel).
- **Escolha do Dev:** cobrança a cada 30 dias de jogo, no mesmo dia para o país inteiro, sobre a avaliação pública do lote com o que há nele (a do leilão e da tela), pro rata de 365 dias. Paga quem é dono no dia, jogador ou empresa; imóvel de governo não paga. Sem caixa, vira dívida com o Município: a empresa entra em inadimplência pelas regras do 25, e ninguém perde o imóvel por isso.
- **Situação:** a lei está no catálogo e pode ser votada, mas nada é cobrado no jogo (`PROPERTY_TAX_ENABLED = False`). Um ensaio liga com `--experiment '{"properties.property_tax": true}'`.
- **Alternativa:** cobrar só de quem tem mais de um imóvel; ou perda do imóvel depois de muito tempo devendo.
- **Onde muda:** `properties/tax.py`, `properties/params.py`.

### PV-43 · Controle de aluguel: o reajuste acontece na renovação — PROVISÓRIA
- **Origem:** R-05; 11 §11.3 (0% a 30%, padrão 10%): "regula reajustes de contratos existentes; não determina o preço inicial de um novo contrato".
- **Escolha do Dev:** nova ação "Propor renovação do aluguel", de qualquer das partes, nos últimos 15 dias do contrato. Mantém partes, unidade e periodicidade, e começa no dia seguinte ao fim: quem mora ou opera ali não sai. O valor sobe no máximo o que a lei permite, e só se o contrato durou 30 dias; baixar pode sempre. A outra parte aceita ou recusa como em qualquer contrato.
- **Consequência:** o locador que não quer o teto pode deixar o contrato acabar e anunciar de novo a preço livre. O 11 permite; se isto for um furo, a alternativa é proibir contrato novo com o mesmo inquilino acima do teto por alguns dias.
- **Onde muda:** `properties/rent.py`, `properties/params.py`.

### PV-44 · Campanha de saúde pública — PROVISÓRIA, DESLIGADA
- **Origem:** R-06; 11 §11.6; 09 §36. **Correção:** a pendência R-06 dizia que o design não definia o efeito. O 11 §11.6.2 define: reduz o tempo de internação em X% (5% a 100%, padrão 10%).
- **Escolha do Dev:** segue o 11 à risca: Presidente escolhe um Estado, Deputado faz campanha nacional; processo legislativo igual ao das leis; custo de R$ 10.000 por Estado a cada 30 dias × 2^(X/50); a reserva é feita ao entrar em vigor, e sem caixa livre a campanha não começa; no fim, o dinheiro vai ao sumidouro. Duas do mesmo tipo e território não se sobrepõem. Vale para internações que começam durante a campanha, em qualquer hospital do território; a de 100% ainda dura 10 minutos.
- **Situação:** só o tipo saúde existe; as campanhas educacional e de investimento ficam para depois. Desligada no jogo (`legislation.campaigns`).
- **Onde muda:** `legislation/campaigns.py`.

### PV-45 · Mensagens entre jogadores — PROVISÓRIA
- **Origem:** R-07; 19 §19.11. **Escolha do Dev:** mensagens privadas com histórico, conversa ligada a um contrato (só entre quem representa as duas partes), bloqueio, denúncia e limites: 30 mensagens por hora de jogo, 5 seguidas sem resposta, 20 conversas novas por dia, sem repetir o mesmo texto.
- **Requisição Especial:** a conversa é anônima dos dois lados, como o 19 manda: "quem pediu" e "interessado nº N". Um bloqueio entre as duas pessoas não a impede, porque a recusa revelaria quem está do outro lado.
- **Privacidade:** só as duas pessoas leem. A administração vê apenas a mensagem denunciada e as 10 anteriores. A decisão de uma denúncia só fica registrada: **punição a jogador não existe no jogo** e não foi inventada.
- **Bots:** frases prontas, uma por assunto; não leem texto e nunca denunciam.
- **Onde muda:** `messaging/`.

### PV-46 · Empresa inquilina — PROVISÓRIA
- **Origem:** R-08; 10 §29. **Escolha do Dev:** prédio comercial ou industrial tem uma unidade alugável, o prédio inteiro. Só aluga a empresa que caberia nele se fosse dona: mesmo tipo de prédio e nível ≥ estrelas. Moradia continua só de pessoas, e ninguém mora em prédio comercial.
- **Fim:** no término, na quebra, na inadimplência além da tolerância ou na falência de qualquer das partes, a empresa deixa o prédio. Se o prédio é vendido, o contrato segue com o novo dono e a inquilina fica.
- **Consequência:** quem perde o prédio continua operando, porque `REQUIRE_LOCATION_TO_OPERATE` está desligado; mas não sobe de estrela sem outro.
- **Onde muda:** `properties/rent.py`, `properties/sites.py`.

### PV-47 · Regras de mercado por categoria — ESTRUTURA PRONTA, SEM VALOR PRÓPRIO
- **Origem:** seção 9 do mandato de 2026-12-30. Cada categoria pode ter o seu corredor da referência, variação diária, janela de vendas e sensibilidade à procura; as margens mínima e máxima já eram por categoria e continuam sendo da lei.
- **Situação:** nenhuma categoria tem número próprio: no jogo, tudo segue igual. Os ensaios testam com `--numbers '{"market": {"food": {"reference_ceiling": 2.5}}}'`.
- **Onde muda:** `market/params.py` → `CATEGORY_RULES`.

### PV-48 · Treino dos Bots pelo retorno vivido — TÉCNICA
- **Origem:** seção 7 do mandato de 2026-12-30. No ensaio de 90 dias nenhum modelo novo foi aprovado do 13º dia em diante.
- **Causa:** o alvo do treino somava ao reward a maior nota prevista para a situação seguinte. O máximo de notas incertas só sobe: o modelo previa 3,3 onde vinha 0,4.
- **Escolha:** o alvo é o retorno que de fato veio até o fim do lote, completado com o valor da última situação; o passo caiu de 0,4 para 0,1.
- **Medição:** nas mesmas decisões gravadas de 12 dias, os 12 modelos foram aprovados (antes, nenhum), e o erro ao prever o dia seguinte foi de 0,97 para 0,20.
- **Como voltar:** `--agent '{"realised": 0, "learning_rate": 0.4}'`.
- **Onde muda:** `bots/tuning.py`, `bots/learning.py`.

### PV-49 · O Bot administra a empresa como quem depende dela — TÉCNICA
- **Origem:** seções 7 e 11 do mandato de 2026-12-30. Cada hábito abaixo corrige algo que os ensaios mostraram; nenhum é trava, e um jogador humano pode fazer o contrário.
- **Abrir empresa onde há lugar:** conta o que um Trabalhar renderia, com as referências, os anúncios e as vendas dos últimos 7 dias, e quantos vendedores já dividem os clientes. Uma vez em dez, tenta outra coisa.
- **Contratar e dispensar pela mercadoria pronta:** insumo guardado não é encalhe. Ninguém é dispensado na primeira semana, e no máximo uma pessoa sai a cada três dias.
- **Repor pelo ritmo das vendas:** com um dia e meio de estoque, compra até três dias.
- **Largar o emprego só com motivo:** salário atrasado, ou vaga aberta que pague um quarto a mais.
- **Contribuir para a milícia uma vez por semana,** e só com um mês de comida guardado.
- **Pouca experiência pesa pouco:** com 200 experiências de uma ação, o modelo confia metade no que aprendeu sobre ela (`doubt`).
- **Como voltar:** `--agent '{"purpose": 0, "management": 0, "doubt": 0}'`.
- **Onde muda:** `bots/ventures.py`, `bots/firm.py`, `bots/purpose.py`, `bots/model.py`.
