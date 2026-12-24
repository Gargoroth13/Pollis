19. Militares e Milícias

Status: REVIEW

Consolidação P0.01 (2026-10-14): este documento recebeu as decisões aprovadas do Game Director (D18–D25, D4c, D19, D20 e Q1–Q12; registradas em CHANGELOG_DEV.md, seção "P0.01 — consolidação documental"). Permanece em REVIEW por dependências de execução listadas em 19.48 (registro monetário P0.07, catálogo P0.02 e cenário). Trechos marcados [ABERTO] não devem ser implementados.

19.0. Objetivo do sistema

O sistema militar existe principalmente para aumentar o agency político dos jogadores. O jogo não deve obrigar os jogadores a aceitar passivamente as decisões do governo: grupos de jogadores podem se organizar, protestar, realizar ações políticas e, em situações extremas, enfrentar o Estado.

Essa possibilidade não é gratuita. Uma milícia precisa de organização, dinheiro, integrantes, recursos e tempo. O Exército funciona como a resposta institucional do governo a esse risco e, portanto, também exige orçamento, pessoal, treinamento, infraestrutura e recursos.

O sistema deve estimular a socialização e a cooperação entre jogadores. Uma pessoa isolada pode participar de uma organização, mas não deve conseguir transformar uma revolta em uma tomada de poder sozinha.

O sistema também deve permanecer integrado ao restante do Polis. Conflitos consomem recursos produzidos e comprados dentro da economia, afetam o orçamento público, retiram jogadores de atividades econômicas e podem gerar hospitalizações e mudanças políticas.

19.1. Exército

O Exército é uma instituição pública formada por jogadores contratados pelo governo como militares.

O cargo militar é incompatível com qualquer outro emprego e com a propriedade de empresas. O jogador escolhe, portanto, entre seguir sua carreira econômica normal ou seguir uma carreira estatal militar.

O militar recebe soldo público e está sujeito ao limite de recebimento diário das regras gerais de remuneração, inclusive ao teto salarial definido pelo sistema de leis. A skill relevante para esse limite é Físico, e o soldo é W × m_patente, com W = salário mínimo vigente e m_patente o multiplicador da patente. A fórmula completa está em 11 — Leis Paramétricas, 11.1.0. Os multiplicadores de patente são parâmetros fixos do sistema (não são leis paramétricas), provisórios [PROV] e calibráveis: Militar 1×, Capitão 2×, General 4×, Marechal 6×. Não há validação automática que obrigue uma patente a ficar abaixo do salário de um cargo político. O soldo é sujeito a S (Físico), a T e aos contadores diários de 11.1.0; o excedente não é pago nem vira obrigação pendente.

O militar não pode ocupar cargo político. Ele deixa o Exército na posse de um cargo político (não na candidatura). As restrições de 19.1 (incompatibilidade com outro emprego e com a propriedade de empresas) permanecem; a preservação da propriedade de empresas prevista para políticos em 06 — Política não se estende a militares.

19.1.1. Entrada

O governo pode contratar jogadores para vagas militares disponíveis.

O número máximo de militares que o governo consegue manter é limitado pela capacidade orçamentária destinada ao Exército. O governo não pode simplesmente contratar um número ilimitado de militares sem possuir recursos para mantê-los.

O Exército é federal. O orçamento é controlado pelo Presidente; o Governador pode sugerir, mas não existe orçamento militar estadual independente. A cadeia de comando e as contratações respeitam as competências de Marechal, General e Capitão (19.2).

Cada militar fica associado a um quartel, que é uma propriedade institucional localizada geograficamente.

19.1.2. Treinamento

Treinamento é uma atividade militar realizada pelo jogador e consome Energia.

Treinar desenvolve principalmente:

Físico;

Especialização Militar.

A eficiência do treinamento é influenciada pelo investimento do governo no Exército.

A Especialização Militar utiliza o sistema geral de especializações do jogo. Não existe uma quarta skill chamada "Experiência Militar".

19.1.3. Período inicial

Militares com menos de 30 dias de serviço não podem ser mobilizados para conflitos.

Eles continuam sendo militares normalmente, podem treinar e desenvolver sua Especialização Militar, mas ainda não possuem elegibilidade operacional para mobilização.

19.2. Hierarquia Militar

A hierarquia do Exército possui quatro níveis principais:

Marechal
General
Capitão
Militar

19.2.1. Marechal

Existe apenas um Marechal do Exército.

O Presidente nomeia o Marechal entre militares existentes que sejam elegíveis. O Presidente não pode nomear alguém que não seja militar.

O Marechal é a autoridade militar superior e coordena o Exército em escala nacional.

O Marechal pode:

promover Generais;

organizar a estrutura geral do Exército;

coordenar respostas militares que envolvam mais de um Estado;

receber pedidos de reforço de Generais;

distribuir e coordenar a mobilização de forças quando necessário.

19.2.2. General

Existe no máximo um General por Estado.

O General é responsável pela coordenação militar daquele Estado.

O General pode:

promover Capitães dentro de seu Estado;

receber pedidos de reforço de Capitães;

coordenar forças de diferentes cidades do Estado;

solicitar ao Marechal reforços de outros Estados quando necessário.

19.2.3. Capitão

Existe no máximo um Capitão por Cidade.

O Capitão coordena os militares baseados naquela cidade e é responsável pela resposta inicial a ações realizadas naquela área.

Quando uma milícia declara uma ação em uma cidade, o Capitão responsável pela região recebe a notificação e seleciona os militares elegíveis que deverão ser mobilizados.

Caso considere a força local insuficiente, o Capitão pode solicitar reforços ao General.

19.2.4. Militar

O militar comum não possui autoridade de comando sobre outros militares.

Sua principal participação no sistema é:

treinar;

desenvolver Especialização Militar;

permanecer disponível para mobilização;

ser mobilizado para ações;

participar de confrontos.

19.3. Quartéis e posicionamento

Cada militar fica associado a um quartel.

A localização do quartel determina onde o militar está baseado e influencia sua elegibilidade para uma mobilização.

O governo precisa distribuir suas forças geograficamente. Concentrar militares perto da capital aumenta sua capacidade de resposta naquela região, enquanto espalhar militares pelo território aumenta a cobertura regional.

Um militar não é considerado elegível para determinada mobilização quando a distância entre seu quartel e o local da ação excede o limite definido pelas regras militares.

Quartéis são Infraestrutura institucional. A construção física de quartéis é classificada como Infraestrutura (projetos e obras públicas, 09 — Orçamento Público); salários, operação e manutenção recorrente pertencem ao orçamento Militar, sem contagem dupla. O cenário pode fornecer quartéis iniciais explícitos, sem exigir um sistema completo de construção de quartéis. Quartéis não são alvos independentes de ações (19.3.1).

19.3.1. Locais institucionais

O escopo mínimo de locais institucionais é vinculado a lotes existentes (08 — Geografia):
- uma Sede do Governo na capital;
- uma Prefeitura por cidade;
- quartéis definidos pelo cenário.

Alvos válidos de ações: cidades, para ações militares e políticas; e a Sede do Governo da capital, como alvo especial de deposição. Quartéis não são alvos independentes. A inscrição de candidatura (06.5) exige presença física no local institucional; ações administrativas não exigem presença. A existência desses locais não implica que jogadores possam comprá-los, vendê-los ou construí-los.

A distância também pode influenciar o tempo necessário para o militar chegar ao local quando ele está dentro do limite de elegibilidade.

19.4. Prontidão

Prontidão é um estado operacional do militar, não uma atividade.

Ela representa se o militar está atualmente disponível para ser selecionado para uma mobilização.

Um militar categorizado como estando em prontidão precisa cumprir as condições operacionais definidas pelo sistema, incluindo:

estar há pelo menos 30 dias no Exército;

possuir Saúde igual ou superior ao limite definido;

estar associado a um quartel elegível para o local do conflito;

não estar hospitalizado;

não estar indisponível por outro conflito ou condição operacional.

O nível de prontidão do Exército como instituição é diferente da simples existência de militares. Uma força grande pode ter baixa capacidade operacional caso parte relevante dela esteja indisponível ou caso o estado operacional do Exército esteja degradado após operações prolongadas.

A recuperação da capacidade operacional do Exército é influenciada pelo tempo e pelo investimento público destinado à recuperação e manutenção da força.

Treinamento melhora as capacidades dos militares; recuperação e manutenção do Exército recuperam sua capacidade operacional.

19.5. Capacidade Orçamentária do Exército

O orçamento militar determina a capacidade do governo de manter e operar o Exército.

O investimento militar pode afetar pelo menos quatro capacidades distintas:

Efetivo

Determina quantos militares o governo consegue manter.

Treinamento

Determina a eficiência com que militares desenvolvem Físico e Especialização Militar.

Recuperação operacional

Determina a velocidade com que o Exército recupera sua capacidade operacional após mobilizações e confrontos.

Operação e logística

Determina a capacidade do governo de manter equipamentos e sustentar operações militares.

O investimento não é aplicado como um multiplicador direto de força durante o cálculo do combate. O dinheiro cria e mantém capacidade institucional.

O orçamento do Exército é federal (19.1.1). O uso de estoque, a encomenda de produção e a reserva de equipamentos obedecem às capacidades efetivamente definidas em 02, 22 e 18, sem presumi-las.

19.6. Equipamentos do Exército

O governo fornece ao Exército os recursos necessários para suas operações.

Entre os recursos militares estão:

Armas Militares;

Armaduras Militares;

Kits de Primeiros Socorros do Exército.

Bombas e outros explosivos não fazem parte da primeira versão do sistema militar.

Os equipamentos são comprados pelo governo por meio do orçamento e armazenados no estoque militar institucional. Armas, armaduras e kits do Exército não podem surgir do nada: o abastecimento recorrente vem de produção ou de fornecimento efetivo (Fluxo B, 19.11), e o cenário pode iniciar com uma dotação explícita e auditável de itens (19.46).

Produtos militares do Exército, com identidades estáveis distintas dos produtos improvisados da milícia (receitas provisórias [PROV], produzidas por empresas Industriais com estrela mínima 2★; detalhamento no catálogo 22, P0.02):
- Armas Militares: Aço + Madeira + Plástico;
- Armaduras Militares: Aço + Plástico;
- Kits de Primeiros Socorros do Exército: Lã + Materiais hospitalares.

O estoque institucional do Exército não possui limite de capacidade nesta versão. O Exército só recebe de um contrato o que esteja efetivamente disponível em estoque do fornecedor ou em dotação de cenário; a reserva de estoque impede que o mesmo item seja prometido a mais de um contrato. Produção sob encomenda não é implementada enquanto essa capacidade não existir.

Os militares mobilizados transportam consigo uma quantidade limitada de equipamentos. A quantidade que pode acompanhar uma mobilização depende da capacidade de carga definida para o sistema.

Equipamentos mobilizados ficam comprometidos com aquela ação. Ao final da ação, os recursos mobilizados são perdidos, salvo as exceções definidas para kits de primeiros socorros.

19.7. Milícias

Uma milícia é uma organização persistente de jogadores, com funcionamento semelhante ao conceito de faction.

Ela possui uma página própria, identidade, liderança, membros, banco e inventário.

19.7.1. Fundação

Um jogador pode fundar apenas uma milícia ao mesmo tempo.

A fundação possui um custo monetário.

O fundador inicialmente ocupa a posição de líder, mas pode transferir a liderança posteriormente.

A milícia não é automaticamente dissolvida quando fica com zero membros: ela fica dormente.

19.7.2. Liderança e cargos

O líder controla a estrutura da milícia e pode:

transferir a liderança;

atribuir cargos internos;

remover membros;

gerenciar permissões internas;

administrar o banco e o inventário da milícia;

iniciar ações;

criar requisições especiais.

Não existe, no primeiro sistema, uma mecânica de eleição interna obrigatória. A liderança é definida pela estrutura de cargos da própria milícia.

Sucessor designado: o líder pode designar um sucessor explícito, alterável, com histórico auditável. Esse sucessor é usado quando a liderança precisa ser transferida automaticamente (19.37).

19.7.3. Membros

Um jogador pode ser membro de uma milícia sem estar mobilizado para uma ação.

Ser membro não impede o jogador de possuir emprego, empresa ou participar normalmente da economia.

A participação em uma ação específica, entretanto, retira o jogador temporariamente de suas atividades normais enquanto durar a ação.

19.7.4. Anonimato

A milícia pode escolher ocultar publicamente sua lista de membros.

Quando a milícia é anônima, sua página pública não exibe sua composição de membros.

O servidor continua sabendo quais jogadores pertencem à organização para fins de cálculo, auditoria e funcionamento das regras.

O anonimato oculta a composição, não o número de membros (14.3.9).

Um político pode ser membro de milícia, e um militar também (19.33).

19.8. Upgrades da Milícia

A capacidade da milícia cresce por meio de upgrades pagos com dinheiro do banco da própria milícia.

Os upgrades são infraestrutura permanente da organização.

Sede

Aumenta o número máximo de membros que a milícia pode possuir.

Arsenal

Aumenta a capacidade de armazenamento de equipamentos no inventário da milícia.

Logística

Aumenta a velocidade com que membros mobilizados conseguem chegar ao local de uma ação.

O sistema não possui um upgrade de Comunicação na primeira versão.

O sistema não possui uma Oficina separada para a milícia na primeira versão. A própria atividade de produção dos membros é suficiente para produzir os recursos permitidos pelas receitas.

Novos upgrades podem ser adicionados futuramente, mas não fazem parte da estrutura necessária para o primeiro Bot Test.

19.9. Banco e Inventário da Milícia

A milícia possui:

dinheiro próprio;

inventário próprio;

capacidade máxima de inventário determinada pelos upgrades;

histórico das operações realizadas.

Jogadores podem doar dinheiro voluntariamente para o banco da milícia.

Os recursos comprados para a milícia entram no inventário coletivo dela, e não no inventário pessoal do jogador.

O inventário da milícia é usado para armazenar insumos e recursos produzidos para as ações da organização.

19.10. Produção de Recursos pela Milícia

Membros da milícia podem produzir determinados recursos utilizando receitas específicas.

Cada membro escolhe individualmente qual receita quer produzir.

A produção funciona da seguinte forma:

O membro escolhe uma receita disponível.

O sistema verifica os insumos no inventário da milícia.

Os insumos são consumidos do inventário da milícia.

O membro gasta Energia para realizar a produção.

A receita gera a quantidade correspondente do produto.

O produto entra diretamente no inventário da milícia.

A produção não transfere os insumos ou o produto para o inventário pessoal do jogador.

A quantidade produzida pode utilizar as regras gerais de skill, especialização e retornos decrescentes já estabelecidas pelo jogo.

A fonte de verdade das receitas é o 22 — Receitas-Produção.

Receitas militares improvisadas

As receitas aprovadas para a primeira versão são:

Produto

Insumos

Armas Improvisadas

Aço + Madeira + Plástico

Armaduras Improvisadas

Aço + Plástico

Kit Médico Improvisado

Lã + Materiais hospitalares

Bombas improvisadas e demais explosivos foram removidos da primeira versão do sistema.

A qualidade dos armamentos não é utilizada. Os produtos possuem apenas quantidade.

19.11. Requisições Especiais e fornecimento ao Exército

A infraestrutura de contratos (18 — Contratos) é reutilizada, sem duplicar sua lógica, em dois fluxos distintos. Ambos mantêm as proteções contra pagamento duplo e entrega duplicada. O 18 recebe adendo prevendo as partes: milícia (anônima) e governo federal como comprador.

Fluxo A — Requisição Especial (comprador: milícia):

Milícias não compram diretamente matérias-primas de Matrizes.

Quando a milícia precisa de materiais ou produtos que não consegue obter diretamente pelo Varejo, o líder pode criar uma Requisição Especial.

Uma Requisição Especial funciona como uma negociação anônima entre uma milícia e uma empresa elegível, como uma Matriz ou uma Indústria.

Funcionamento

O líder da milícia cria uma requisição informando o produto, quantidade e condições desejadas.

Empresas elegíveis podem encontrar e responder à requisição.

Durante a negociação:

o líder da milícia permanece anônimo para a empresa;

a empresa permanece anônima para a milícia;

ambos podem se comunicar dentro da página da negociação;

o servidor mantém a identidade real dos envolvidos para auditoria e aplicação das regras.

Quando as partes fecham o acordo, a compra é considerada concluída imediatamente do ponto de vista comercial.

Isso significa que preço, quantidade e obrigação de fornecimento ficam definidos naquele momento.

Entretanto, os produtos não entram imediatamente no inventário da milícia. Existe um tempo de entrega, após o qual os itens chegam ao inventário da milícia.

A requisição fechada não pode ser utilizada para movimentar novamente o mesmo pagamento ou a mesma quantidade de produto.

Regras financeiras do Fluxo A:
- o banco da milícia financia a compra;
- o pagamento entra em conta de retenção no fechamento e é liberado conforme as condições de entrega;
- o produto entra no inventário da milícia;
- o anonimato público é preservado e as identidades reais ficam disponíveis para auditoria;
- o imposto sobre vendas se aplica;
- não há taxa de correio;
- o acordo não pode ser fechado sem fundos suficientes ou garantia de fornecimento válida;
- o valor retido nunca está disponível ao mesmo tempo para comprador e vendedor (registro monetário, P0.07).

Fluxo B — Fornecimento ao Exército (comprador: governo federal):

- o governo federal é o comprador e paga com o caixa federal, conforme o orçamento militar e os compromissos;
- a entrega vai ao estoque militar institucional;
- usa o mesmo motor de contratos e as mesmas proteções contra pagamento e entrega duplos;
- uso do estoque, encomenda de produção e reserva obedecem às capacidades realmente definidas em 02, 22 e 18, sem presumi-las;
- os impostos seguem as regras gerais, sem contagem dupla.

19.12. Mobilização de uma Milícia

A milícia possui membros e membros mobilizados. As duas coisas não são equivalentes.

Quando o líder declara uma ação, os membros recebem a possibilidade de participar.

Cada jogador decide individualmente se irá se deslocar para o local da ação.

Os jogadores podem se organizar livremente por chat e combinar sua mobilização antes ou depois do início oficial da ação.

A partir do momento em que um jogador se compromete com a ação e começa seu deslocamento, ele deixa de poder exercer normalmente outras atividades incompatíveis com a participação.

Um membro conta como combatente presente somente quando efetivamente chega ao local da ação.

Portanto, uma milícia pode possuir, por exemplo, 500 membros, declarar uma ação, ter 250 membros se deslocando e terminar com 180 membros efetivamente presentes quando o confronto começar.

O upgrade de Logística reduz o tempo de deslocamento até o local da ação.

19.13. Mobilização do Exército

Quando uma milícia declara uma ação, o Exército é imediatamente notificado.

O tempo da ação começa a correr no momento da declaração. O governo não recebe tempo adicional antes do início da contagem.

O Capitão responsável pela região avalia os militares em estado de prontidão e seleciona aqueles que deverão responder.

Os militares selecionados são transportados automaticamente para o local da ação.

O deslocamento é automático e seu tempo depende da localização do militar, das regras de distância e da capacidade logística definida para o Exército.

O Capitão pode solicitar reforços ao General.

O General pode solicitar apoio adicional ao Marechal quando a situação ultrapassar a capacidade regional.

Militares que ainda não chegaram ao local não participam do cálculo do confronto.

19.14. Condições para participação de um militar

Um militar só pode participar de uma mobilização quando:

está há pelo menos 30 dias no Exército;

possui Saúde igual ou superior ao limite definido;

possui um quartel elegível para a ação;

está dentro da distância operacional permitida;

está em estado de prontidão;

não está hospitalizado;

não está comprometido com outro conflito.

Saúde abaixo do limite de mobilização não remove o jogador do Exército. Apenas o impede de ser selecionado para aquela mobilização.

19.15. Estrutura das Ações

Uma ação é uma operação política ou militar realizada por uma milícia em um local específico.

Toda ação possui:

milícia responsável;

local;

tipo de ação;

data e hora de início;

duração máxima;

pontuação alvo ou condição de encerramento;

participantes;

recursos mobilizados;

estado atual;

resultado.

Existem dois tipos principais:

ação pacífica;

ação violenta.

A duração máxima e a pontuação alvo são determinadas com base no valor econômico do local, utilizando a arrecadação de impostos da região como referência.

Quanto maior a arrecadação relevante do local, maior tende a ser a pontuação necessária e maior pode ser a duração máxima da ação.

Os números exatos dessas relações são parâmetros de balanceamento.

A janela de referência é de 30 dias [PROV], congelada no início da ação, tanto para a pontuação alvo quanto para a duração.

19.16. Arrecadação e Objetivos

A arrecadação tributária é coletada diariamente e posteriormente repassada ao nível superior de governo conforme o ciclo definido pelo sistema orçamentário.

Quando uma ação começa, o jogo determina o valor econômico relevante daquela região para a ação.

Esse valor é utilizado para determinar:

a pontuação alvo;

a duração máxima.

A ação passa a operar com esses valores definidos no início. O valor do objetivo não deve aumentar ou diminuir arbitrariamente no meio da mesma ação.

Atribuição territorial da arrecadação (09 — Orçamento Público, 45.5):
- imposto sobre vendas: cidade do estabelecimento vendedor;
- imposto sobre salários: cidade da empresa pagadora;
- IPTU: cidade do imóvel;
- outros impostos: somente quando a atribuição estiver definida.

A coleta continua centralizada; a localização é um atributo de rastreio, não um caixa local.

Retenção durante a ação (pacífica ou violenta): o imposto efetivamente arrecadado e vinculado à região durante a ação fica em conta de retenção do registro monetário (P0.07), e não no caixa federal disponível. Vitória da milícia: o valor retido vai ao banco da milícia. Repressão, derrota ou falha: o valor retido é liberado ao caixa federal. A mesma receita nunca está nos dois lugares. Os 30 dias anteriores à ação não são retirados retroativamente. Nenhum beneficiário é inventado.

19.17. Ações Pacíficas

Uma ação pacífica é uma tentativa de obter pressão ou controle político sem iniciar automaticamente um confronto violento.

Ao declarar uma ação pacífica:

a arrecadação do local fica retida durante a ação (19.16);

os membros da milícia que participam da ação ficam impedidos de trabalhar e estudar durante sua participação;

a ação possui uma barra de Supressão;

os membros participantes realizam a ação para reduzir a Supressão;

militares mobilizados podem executar a ação Suprimir, aumentando a Supressão.

A taxa de alteração da Supressão depende da quantidade de participantes efetivamente presentes e dos modificadores operacionais aplicáveis ao grupo militar.

Encerramento por supressão

Se a Supressão alcançar o valor necessário antes de a milícia concluir seu objetivo, a ação termina como uma ação pacífica reprimida.

A arrecadação retida é liberada ao caixa federal (19.16).

A milícia sofre as consequências da ação e entra no estado de recuperação/cooldown definido para ações pacíficas reprimidas.

O valor exato do cooldown é parâmetro de balanceamento.

Sucesso pacífico

A milícia pode concluir uma ação pacífica sem combate.

O sucesso ocorre quando a condição de progresso da ação é atingida antes da supressão encerrar a operação ou do prazo terminar.

Se o local for a sede do governo da capital, o sucesso da ação provoca a deposição do governo.

19.18. Ações Violentas

A ação violenta representa uma tentativa explícita de obter controle de um local por meio de confronto com as forças do governo.

Quando a ação é declarada:

o cronômetro começa imediatamente;

membros da milícia iniciam seu deslocamento por decisão própria;

o Exército é notificado;

militares elegíveis começam a ser enviados automaticamente ao local;

o confronto começa quando a ação possui os participantes necessários para sua resolução.

O objetivo da milícia é alcançar sua pontuação alvo.

O objetivo do Exército é impedir que isso aconteça até que o tempo máximo da ação seja atingido.

19.19. Presença e participantes do conflito

Somente jogadores que chegaram efetivamente ao local contam como participantes presentes naquele momento.

Jogadores ainda em deslocamento não entram no cálculo de poder.

A quantidade de equipamentos levados ao local também depende da quantidade que os participantes conseguem transportar individualmente.

Um combatente não pode carregar uma quantidade ilimitada de recursos para beneficiar todo o grupo.

19.20. Poder Humano

O Poder Humano representa a capacidade de combate fornecida pelos próprios jogadores presentes no conflito.

A fórmula conceitual é:

Poder Humano
= número de combatentes
× média de Físico
× eficiência da Especialização Militar

A Especialização Militar utiliza a mesma lógica de retornos decrescentes empregada pelas outras especializações do jogo.

Os valores e a função exata de eficiência são parâmetros de balanceamento e serão ajustados com Bots.

Como o crescimento de Físico é infinito, a curva de eficiência deve ser construída de modo a evitar que um único jogador extremamente veterano distorça completamente a força de uma organização.

19.21. Cobertura de Equipamento

Os equipamentos não possuem qualidade.

Apenas sua quantidade é relevante.

Cobertura de Armamento

Representa a proporção de combatentes que possuem armas disponíveis.

Cobertura de Armamento
= MIN(Armas disponíveis / Combatentes, 1)

Exemplos:

100 combatentes + 50 armas = 50% de cobertura;

100 combatentes + 100 armas = 100% de cobertura;

100 combatentes + 120 armas = 100% de cobertura.

Armas excedentes continuam armazenadas/mobilizadas, mas não aumentam a cobertura acima de 100%.

Cobertura de Armadura

Segue a mesma lógica:

Cobertura de Armadura
= MIN(Armaduras disponíveis / Combatentes, 1)

Exemplos:

100 combatentes + 50 armaduras = 50% de cobertura;

100 combatentes + 100 armaduras = 100% de cobertura;

100 combatentes + 120 armaduras = 100% de cobertura.

19.22. Poder Operacional

O Poder Operacional representa quanto da capacidade humana e material do grupo pode ser efetivamente empregada naquele conflito.

A estrutura conceitual é:

Poder Operacional
= Poder Humano
× Cobertura de Armamento
× Cobertura de Armadura
× outros modificadores concretos

Os modificadores adicionais devem representar exclusivamente fatores que possuem uma função mecânica clara no jogo.

No Exército, a prontidão institucional e a estrutura de comando podem atuar nessa camada.

Na milícia, somente modificadores concretos e previamente definidos devem ser aplicados. Nenhuma variável abstrata deve ser criada apenas para aumentar a complexidade da fórmula.

O multiplicador de QoL nacional (19.42) é um modificador concreto definido e é aplicado exclusivamente a esta camada de Poder Operacional da milícia.

19.23. Confronto Diário

A resolução de uma ação violenta ocorre ao final de cada dia da ação.

Nesse momento o sistema calcula:

combatentes presentes de cada lado;

Poder Humano de cada lado;

cobertura de armamentos;

cobertura de armaduras;

Poder Operacional;

resultado do confronto daquele dia;

ferimentos e hospitalizações;

uso de kits de primeiros socorros;

alteração da pontuação de controle.

Os recursos comuns mobilizados não são consumidos diariamente. Eles permanecem comprometidos e são perdidos quando a ação termina, conforme as regras de encerramento.

19.24. Comparação de Poder

O confronto compara o Poder Operacional dos dois lados.

A relação de poder pode ser representada por:

Razão de Poder
= Poder Operacional da Milícia
/ Poder Operacional do Exército

Uma razão de 1 representa equilíbrio.

Valores acima de 1 indicam vantagem da milícia.

Valores abaixo de 1 indicam vantagem do Exército.

A relação altera a probabilidade e a intensidade dos resultados, mas não determina automaticamente o vencedor.

Existe um fator de aleatoriedade controlado para impedir que conflitos sejam completamente determinísticos.

Quanto maior a vantagem de um lado, maior deve ser sua probabilidade de obter um resultado favorável. Ainda assim, uma força inferior pode vencer ocasionalmente.

A aleatoriedade não deve ser suficiente para transformar uma diferença gigantesca de poder em um resultado equiprovável.

19.25. Resultado do Combate e Baixas

Uma vitória não significa destruir completamente o adversário.

Cada ciclo de combate pode produzir ferimentos e hospitalizações em ambos os lados.

O resultado do confronto determina:

quantos participantes continuam aptos a lutar;

quantos ficam hospitalizados;

quanto a milícia avança ou recua no controle do objetivo;

o desgaste operacional do Exército.

A quantidade de baixas deve ser uma função contínua da diferença de poder e dos equipamentos disponíveis, e não um resultado binário baseado simplesmente em "venceu/perdeu".

Uma vantagem pequena deve gerar perdas relativamente pequenas.

Uma vantagem muito grande pode gerar perdas significativamente maiores do lado derrotado.

A forma matemática exata dessa conversão é um parâmetro de balanceamento para o Bot Test.

19.26. Kits de Primeiros Socorros

Kits de primeiros socorros são uma exceção ao consumo final dos recursos mobilizados.

Durante o confronto, quando os efeitos do combate geram ferimentos suficientes para exigir tratamento, o sistema consome kits disponíveis para reduzir a quantidade de combatentes que precisam ser hospitalizados.

Os kits são consumidos quando utilizados, e não apenas no final da ação.

Kits não utilizados permanecem sujeitos à regra geral dos recursos mobilizados e são perdidos ao final da ação quando estiverem comprometidos com ela.

A eficiência exata dos kits será definida e balanceada posteriormente.

Nota de terminologia (aprovada): os kits da milícia chamam-se Kit Médico Improvisado (19.10) e os do Exército, Kits de Primeiros Socorros do Exército (19.6). São produtos distintos com identidades estáveis próprias no catálogo 22; a renomeação dos produtos no 22 é executada na P0.02.

19.27. Controle e Pontuação

O objetivo da ação violenta é conquistar Pontos de Controle.

A pontuação atual não representa "vida" do adversário. Ela representa o grau em que a milícia está conseguindo cumprir o objetivo político/militar daquela ação.

A vantagem operacional do ciclo determina quanto Controle a milícia obtém ou perde.

A pontuação pode:

aumentar quando a milícia possui vantagem;

aumentar mais rapidamente quando sua vantagem é significativa;

permanecer praticamente estável quando os lados estão equilibrados;

diminuir quando o Exército consegue recuperar o controle.

Assim, a vitória não depende apenas de vencer um único confronto. A milícia precisa acumular controle suficiente para alcançar o objetivo antes do prazo.

A função que converte a diferença de Poder Operacional em Pontos de Controle deve possuir crescimento suave e ser parametrizada para o Bot Test.

19.28. Duração e Vitória

Toda ação violenta possui:

uma pontuação alvo;

um prazo máximo.

A milícia vence se sua pontuação alcançar o alvo antes do prazo máximo.

O Exército vence se o prazo máximo for alcançado sem que a milícia atinja o alvo.

Uma vantagem temporária do Exército não encerra automaticamente a ação, assim como uma vantagem temporária da milícia não garante a vitória.

O objetivo é produzir uma disputa contínua pelo controle do local durante a duração da ação.

19.29. Perda e Consumo de Recursos

Os recursos comuns utilizados em uma ação são comprometidos no início ou durante a mobilização, mas não são consumidos diariamente.

Quando a ação termina, os recursos mobilizados são perdidos.

Isso inclui os recursos transportados tanto pela milícia quanto pelo Exército.

A exceção são os kits de primeiros socorros, que são consumidos quando utilizados durante o confronto.

A regra impede que os participantes recuperem automaticamente seus equipamentos após investir em uma ação, tornando cada operação uma decisão econômica real.

19.30. Vitória da Milícia

Quando uma ação violenta é concluída com sucesso:

a milícia recebe o resultado político da ação;

os recursos mobilizados dos dois lados são perdidos;

os militares envolvidos sofrem as consequências definidas pelo resultado;

participantes derrotados podem ser enviados ao hospital;

a arrecadação retida e vinculada à região conquistada durante a operação é transferida da conta de retenção para o banco da milícia (19.16).

A milícia pode então utilizar seu dinheiro para reorganizar sua estrutura, comprar recursos, produzir novos itens e realizar novas ações.

19.31. Vitória do Exército

Quando o Exército encerra uma ação violenta com sucesso:

a milícia não alcança o objetivo;

os recursos mobilizados dos dois lados são perdidos;

os milicianos envolvidos são encaminhados ao hospital conforme a severidade definida para o resultado;

a arrecadação retida da região é liberada ao caixa federal (19.16).

A vitória do Exército não dissolve automaticamente a milícia.

A milícia continua existindo e pode organizar ações futuras, sujeita às consequências e ao cooldown aplicável àquela operação.

19.32. Hospitalização

Não existe morte de jogadores como consequência de combate militar.

Um participante que sofre ferimentos suficientes é enviado ao hospital.

O tempo de hospitalização varia de acordo com a severidade do resultado e é definido em horas, não necessariamente em dias.

Enquanto estiver hospitalizado, o jogador fica temporariamente impedido de participar das atividades normais incompatíveis com sua condição, incluindo novas ações militares.

Isso cria uma perda real de participação sem eliminar permanentemente o personagem.

O tempo de hospitalização pode ser reduzido pelos sistemas de saúde já definidos no jogo.

O combate pode impor o estado compartilhado Hospitalizado (04 — Dia a Dia), com duração conforme a severidade [PROV]. No primeiro Bot Test o combate não reduz a Saúde: a ausência de fórmula de dano é uma limitação aprovada, não uma pendência. O estado bloqueia as atividades definidas no 04 e as ações militares incompatíveis. O limite mínimo de Saúde para mobilização é uma regra separada (19.14). O 04 reconhece hospitalização originada em outros sistemas.

19.33. Ações e Comprometimento do Jogador

Um jogador que participa de uma ação deixa de poder trabalhar ou estudar enquanto estiver participando dela.

O jogador não pode participar simultaneamente de duas ações.

Depois que a ação termina, o jogador retorna à disponibilidade normal, salvo se estiver hospitalizado.

Não existe cooldown geral obrigatório entre Exército e Milícia.

Um jogador pode entrar em uma milícia mesmo tendo sido militar anteriormente.

Um militar pode se tornar membro de uma milícia.

Um político também pode ser membro de milícia (19.7.4).

O sistema não tenta impedir essa troca como mecanismo de segurança ou espionagem. Informações e estratégias internas são problemas que as próprias organizações devem administrar.

19.34. Ação Pacifica Reprimida

Uma ação pacífica possui uma barra de Supressão.

Os participantes da milícia realizam a ação e diminuem essa barra.

Militares mobilizados podem utilizar a ação Suprimir para aumentá-la.

Se a Supressão atingir o limite necessário, a ação termina.

A milícia não perde sua existência por causa disso, mas a organização entra no cooldown específico de ações pacíficas definido pelo balanceamento.

Os membros participantes permanecem sujeitos às consequências normais da participação na ação.

19.35. Tomada de Poder

A tomada de poder é uma consequência política possível de uma ação bem-sucedida na sede do governo da capital.

Não é necessário vencer uma única batalha total contra o Exército para derrubar o governo.

A milícia precisa concluir com sucesso uma ação cujo objetivo seja a sede do governo da capital.

Essa ação pode ser:

pacífica;

violenta.

Se uma ação pacífica for concluída com sucesso na sede do governo da capital, o governo é deposto sem que seja necessário um resultado militar violento.

Se uma ação violenta for concluída com sucesso na sede do governo da capital, o governo é deposto como consequência da conquista do objetivo.

A tomada de poder deve permanecer difícil principalmente porque chegar e permanecer com Controle suficiente na sede do governo exige organização, participantes, recursos, logística e capacidade de superar a resposta do Estado.

19.36. Renúncia do Presidente

O Presidente pode renunciar voluntariamente durante uma crise antes de sofrer uma derrota total.

A renúncia encerra a disputa pelo cargo e inicia o processo de sucessão definido pelo sistema político.

A renúncia não é classificada automaticamente como uma vitória militar da milícia; ela representa uma solução política para a crise.

19.37. Governo após Deposição

Quando uma milícia conclui com sucesso uma ação na sede do governo da capital e o governo é deposto:

o líder da milícia vencedora assume a Presidência;

a estrutura política regular continua existindo;

a nova Presidência pode exercer as competências normais do cargo;

o novo Presidente poderá nomear membros de tribunal superior quando esse mecanismo existir (este documento não pressupõe sua existência no primeiro Bot Test);

o emprego contratado do novo Presidente é encerrado, a propriedade de empresas é preservada com restrição a contratos públicos (06.23), mandato conta para o limite de mandatos consecutivos (06.9) e o cargo político anterior fica vago (06.24);

a liderança da milícia é transferida: primeiro o sucessor explicitamente designado (19.7.2); se não houver, o membro associado mais antigo ainda vinculado (determinístico, com resolução de empate auditável); se não houver membros, a milícia fica dormente (não é dissolvida).

A nova Presidência não recebe liberdade para ignorar as travas constitucionais existentes.

As garantias constitucionais de moradia e educação permanecem válidas após uma tomada de poder.

Outras milícias continuam podendo existir e novas milícias continuam podendo ser fundadas conforme as regras normais.

O novo governo passa a controlar o Exército existente e o orçamento militar, conforme as regras de governo.

19.38. Exército após uma Deposição

Uma tomada de poder não dissolve automaticamente todo o Exército.

A estrutura militar continua existindo sob o novo governo, mas pode ser reorganizada por decisão política.

Militares continuam sendo jogadores com sua carreira e Especialização Militar preservadas.

Isso evita que uma mudança política apague o progresso individual dos jogadores e, ao mesmo tempo, permite que o novo governo altere a estrutura de comando e o nível de investimento militar.

Mudanças mais profundas, como dissolução ou reconstrução completa do Exército, dependem de decisões futuras do sistema político e não são uma consequência automática da deposição.

19.39. Vitória, Derrota e Escala de Resultados

O resultado de uma ação não precisa ser binário em todos os seus efeitos.

Uma ação pode produzir:

fracasso;

derrota;

sucesso limitado;

vitória;

vitória decisiva.

A ação, entretanto, possui uma condição objetiva de encerramento baseada em sua pontuação, Supressão ou prazo.

A escala de resultado existe para determinar a intensidade das consequências:

quantidade de feridos;

duração de hospitalização;

perda de prontidão;

custo operacional;

quantidade de Controle conquistado ou perdido;

desgaste dos recursos.

A parametrização dessa escala será definida durante o Bot Test.

19.40. Integração com o Orçamento Público

O Exército é financiado pelo orçamento do governo federal, controlado pelo Presidente (19.1.1). Não há orçamento militar estadual independente.

Classificação: construção física de quartéis é Infraestrutura; salários, operação e manutenção recorrente são Militar (09 — Orçamento Público, 45).

O orçamento militar precisa comportar:

salários dos militares;

treinamento;

manutenção;

recuperação operacional;

aquisição de equipamentos;

custos extraordinários de mobilização e repressão.

Ações prolongadas podem tornar-se financeiramente insustentáveis.

O governo pode, portanto, vencer militarmente confrontos individuais e ainda perder a capacidade de sustentar uma campanha prolongada.

O sistema orçamentário deve registrar essas despesas normalmente, com seus valores visíveis e auditáveis.

19.41. Integração com Empresas e Mercado

O sistema militar participa da economia do Polis.

A milícia pode:

receber doações;

comprar produtos no Varejo;

produzir recursos com seus membros;

utilizar Requisições Especiais para negociar anonimamente com empresas;

consumir recursos em ações.

O Exército pode:

comprar equipamentos por meio do orçamento público (Fluxo B, 19.11);

adquirir produtos de empresas elegíveis (Fluxo B, 19.11);

consumir equipamentos em operações.

Isso faz com que conflitos militares movimentem recursos e dinheiro dentro da economia em vez de criar equipamentos automaticamente.

19.42. Integração com Saúde e QoL

Participar de conflitos pode gerar hospitalização e afastamento temporário das atividades do jogador.

A eficiência do sistema de saúde influencia o tempo necessário para o retorno dos jogadores ao jogo normal.

A QoL nacional média também influencia o Poder Operacional das milícias (19.22).

Quanto menor a QoL nacional, maior a capacidade relativa de mobilização das milícias.

A lógica é intencional: um governo que mantém uma QoL nacional baixa cria condições para que a oposição organizada consiga mobilizar mais jogadores.

Para este sistema, a QoL nacional é a média da QoL Base efetiva dos jogadores ativos do país, usando o critério de atividade de 72h de 14.3.11, em um snapshot calculado no tick diário. O jogo não possui NPCs.

A referência 1 da fórmula não é uma nova lei paramétrica. Com QoL nacional 0.5, o multiplicador inicial é 1.5, sem ajuste oculto.

Sem jogadores ativos, usa-se o último snapshot válido de QoL nacional. Se nenhum snapshot válido existir, o multiplicador é 1 e o detalhamento exibe "QoL nacional indisponível". Não há mínimo de jogadores ativos nem ajuste oculto à fórmula (aprovado).

O modificador conceitual permanece:

Se QoL >= 1:
    multiplicador = 1

Se QoL < 1:
    multiplicador = 1 + (1 - QoL)

Esse multiplicador é aplicado exclusivamente à camada de Poder Operacional da milícia (19.22), e não altera o número permanente de membros que ela possui.

19.43. Força da Milícia e QoL

A influência da QoL deve aumentar a capacidade relativa da milícia sem substituir seus demais requisitos.

Uma milícia ainda precisa possuir:

membros;

participantes dispostos a se mobilizar;

recursos;

equipamentos;

capacidade logística;

organização suficiente para realizar a ação.

QoL baixa não cria combatentes automaticamente.

Ela torna mais eficiente o Poder Operacional dos membros existentes (19.22 e 19.42).

19.44. Auditoria

Operações militares e econômicas relevantes devem ser rastreáveis.

O sistema deve conseguir registrar, no mínimo:

criação e encerramento de ações;

liderança responsável;

participantes;

mobilização;

deslocamento;

equipamentos comprometidos;

equipamentos consumidos;

produção de recursos;

compras;

Requisições Especiais;

gastos públicos;

resultados do confronto;

hospitalizações;

alteração da pontuação;

deposições e renúncias.

As identidades ocultas em mecanismos de anonimato continuam visíveis para o servidor e podem ser utilizadas para auditoria.

19.45. Regras que não fazem parte da primeira versão

Ficam fora do Bot Test inicial:

morte permanente;

qualidade de armamentos;

bombas e explosivos complexos;

armas com atributos individuais;

uma skill adicional de experiência militar;

cooldown obrigatório para trocar entre Exército e Milícia;

sistema de espionagem para impedir trocas de lado;

eleição interna obrigatória de líderes de milícia;

guerra internacional;

uma infraestrutura de Oficina separada para a milícia;

upgrade de Comunicação;

microgerenciamento individual de cada soldado pelo governo;

manutenção detalhada por item;

árvore extensa de cargos militares.

19.46. Bot Test

O Bot Test deve avaliar principalmente se o sistema produz conflitos interessantes sem tornar a violência automaticamente dominante ou irrelevante.

Devem existir cenários envolvendo:

Governo com QoL alta

Milícias devem possuir menor vantagem de mobilização relativa.

Governo com QoL baixa

Milícias devem conseguir mobilizar proporcionalmente mais membros.

Exército pequeno e bem treinado

Deve ser capaz de resistir a forças civis maiores em determinadas condições.

Exército grande e mal financiado

Deve existir possibilidade de deterioração operacional e dificuldade de sustentar campanhas longas.

Milícia grande e pobre

Deve possuir muitos membros, mas dificuldade real para adquirir e fabricar equipamentos.

Milícia pequena e bem financiada

Deve conseguir realizar operações de qualidade sem se tornar automaticamente capaz de vencer forças muito maiores.

Conflito prolongado

O custo acumulado deve ser significativo para o governo e para a milícia.

Ação pacífica

Deve ser possível obter resultado político sem combate.

Ação violenta

Deve ser possível vencer o objetivo mesmo sem destruir completamente o Exército.

Tentativa de deposição

Deve ser uma ocorrência rara, mas possível, especialmente quando o governo negligencia gravemente as condições que alimentam a mobilização popular.

Cenário inicial (D4c e R-BT-01): o cenário é configurável e os ocupantes são contas reais de jogadores ou bots. Ele define Exército e milícias iniciais (contas reais, quartéis, dotações monetárias com origem documentada, estoque inicial de equipamentos como dotação explícita e auditável de itens, dotações para bancos de milícia). Não há NPCs nem transações fictícias. O cenário não pode deixar territórios politicamente inoperantes e não concede exceção de elegibilidade.

Os números de dano, pontuação, consumo, duração, hospitalização, custos e eficiência devem permanecer parametrizados até o resultado dos testes com Bots.

19.47. Princípios de Balanceamento

O sistema deve preservar os seguintes princípios:

Agency: jogadores podem contestar o governo de forma concreta.

Cooperação: ações importantes exigem organização entre múltiplos jogadores.

Custo: nenhuma revolta relevante deve ser gratuita.

Assimetria: Exército profissional e milícias devem possuir vantagens diferentes.

Economia: ambos os lados devem consumir recursos que passam pela economia do jogo.

Geografia: localização, quartéis e deslocamento devem importar.

Tempo: ações prolongadas devem criar decisões estratégicas e custos acumulados.

Aleatoriedade controlada: força deve alterar fortemente as probabilidades, mas não determinar todos os resultados de maneira absoluta.

Sem morte: combate gera perdas temporárias por hospitalização, não exclusão permanente de personagens.

Legibilidade: toda variável utilizada em uma fórmula deve possuir uma consequência concreta e compreensível no jogo.

Parametrização: números de balanceamento devem poder ser ajustados sem alterar a estrutura do sistema.

Integração: militar, política, orçamento, economia, saúde, QoL e geografia devem funcionar como partes do mesmo simulador.

19.48. Dependências de execução (motivo do status REVIEW)

As decisões de design deste documento foram aprovadas pelo Game Director. Permanecem dependências de execução:

- P0.02: receitas, nomes e permissões dos produtos militares no catálogo 22 (receitas provisórias em 19.6).
- P0.07a/P0.07b: registro monetário, conta de retenção (19.16), sumidouro explícito para fundação e melhorias de milícia, contratos A e B (19.11) e dotações de cenário.
- Cenário (P1.18): quartéis, Exército e milícias iniciais, saldos e estoques iniciais.
- Parâmetros de balanceamento provisórios [PROV]: janela de 30 dias, durações, pontuações, hospitalização por severidade, custos e melhorias de milícia, multiplicadores de patente.
- Limitação aprovada: sem fórmula de dano; combate não reduz Saúde nesta versão.

## Complemento de design — decisões do GD de 2026-12-24

> Decisões novas nesta data (`CHANGELOG_DEV.md`, 2026-12-24). O estado do documento não muda.

- **Confirmado:** alistamento direto em vaga aberta, cumpridos os requisitos; entrada em milícia por pedido aprovado pelo líder.
- **Números e fórmulas de combate:** propostas experimentais, com simulação, até aprovação do GD.

## Complemento de implementação — 2026-12-24

- Fluxo B (§19.11) implementado sobre o motor de Contratos, com entrega no estoque público da União e sem encomenda de produção. O cenário pode dotar itens com origem explícita (§19.46).
- Números e fórmulas do restante: proposta em `19a`, não aprovada.
