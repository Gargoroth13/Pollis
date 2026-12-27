POLIS — Terceira sessão de desenvolvimento autônomo estendido
Repositório: https://github.com/Gargoroth13/Pollis

Você está autorizado a retomar imediatamente o desenvolvimento do Polis, em regime de autonomia operacional estendida.

O relatório das simulações de 24 e 25 de dezembro foi analisado pelo Game Director juntamente com a auditoria independente.

Diversas decisões foram tomadas. As demais pendências receberão definições provisórias para permitir o avanço do desenvolvimento.

O objetivo desta sessão é aproximar o jogo o máximo possível de sua versão funcional completa para o primeiro Bot Test.
1. Nova diretriz de desenvolvimento
A prioridade atual é concluir as implementações antes de realizar o balanceamento econômico definitivo.

Os grandes ensaios econômicos deverão acontecer quando a maior parte dos sistemas estiver operacional, evitando conclusões precipitadas baseadas em uma economia incompleta.

Continuam obrigatórios durante todo o desenvolvimento:
- Testes unitários.
- Testes de integração.
- Testes de concorrência.
- Auditorias de integridade.
- Testes de regressão.
- Pequenas simulações de validação funcional.
- Benchmarks necessários às otimizações.
Não interrompa o desenvolvimento para realizar repetidamente grandes simulações de balanceamento enquanto ainda existirem sistemas econômicos relevantes pendentes de implementação.
2. Autoridade e decisões provisórias
Preserve a hierarquia de autoridade estabelecida anteriormente.

Decisões explícitas do Game Director e decisões originais registradas antes das implementações possuem prioridade sobre interpretações do código.

Não solicite novamente decisões anteriormente tomadas.

Nesta sessão, fica estabelecida uma ampliação da sua autonomia:
- Decisões identificadas como APROVADAS neste mandato constituem regras de design.
- Decisões identificadas como PROVISÓRIAS estão autorizadas para implementação, integração e merge, permanecendo sujeitas à revisão posterior.
- Parâmetros quantitativos indefinidos poderão receber valores provisórios fundamentados, sempre configuráveis.
- Propostas anteriores compatíveis com este mandato poderão ser utilizadas como referência.
- Se surgir uma lacuna localizada de gameplay, escolha uma solução provisória conservadora, coerente com os sistemas existentes, documente-a e prossiga.
- Se a lacuna envolver uma alteração estrutural irreversível ou contrariar uma decisão aprovada, isole somente o componente dependente e continue com os demais trabalhos.
Crie um registro consolidado de decisões provisórias contendo origem, justificativa, parâmetros, consequências e sistemas afetados.

Não transforme uma solução provisória em decisão definitiva sem aprovação.
3. Decisões aprovadas pelo Game Director
PARTE 1 — Capital inicial e progressão
- O jogador deve passar por uma fase introdutória como trabalhador.
- A fundação da primeira empresa deve representar uma conquista econômica relevante.
- Preservar os custos de fundação anteriormente aprovados.
- Não introduzir exigências adicionais de experiência profissional ou idade de conta para fundar empresas neste momento.
- O jogador pode continuar empregado em outra empresa após tornar-se proprietário.
- A fase escolar integra a experiência introdutória.
- O capital inicial definitivo será escolhido durante o balanceamento final.
Provisório: utilizar R$ 5.000 para novos jogadores nos cenários comuns de desenvolvimento, mantendo as dotações de empresas preexistentes separadas e auditáveis.

Preservar as demais configurações experimentais para comparações futuras.
PARTE 2 — Empresas, comércio e trabalho
2.1. Capacidade automática de venda — P-15
Implementar capacidade automática de vendas para estabelecimentos comerciais.
- Disponível independentemente da presença de funcionários ou proprietário ativo.
- Crescente conforme as estrelas da empresa.
- Capacidade bastante limitada.
- Vendedores aumentam significativamente a capacidade comercial.
- Consome estoque normalmente.
- Respeita preços, impostos e demais restrições comerciais.
- Não cria mercadorias ou recursos.
- Preserva as regras específicas de insolvência e liquidação.
Os valores devem permanecer parametrizados para balanceamento.

A contratação de vendedores deverá continuar representando uma vantagem econômica relevante.
2.2. Salário do proprietário — P-04
O proprietário que renunciar voluntariamente ao salário poderá reativá-lo após sete dias de jogo, desde que a empresa esteja financeiramente regular.

Preservar a impossibilidade de apagar retroativamente obrigações salariais.
2.3. Taxa de troca de produção — P-01
Manter a taxa aprovada de 1% do custo de fundação.

O destinatário será o Município onde a empresa opera.
2.4. Sistema dinâmico de preços — P-03
Implementar um sistema de preços dinâmicos para os produtos comercializáveis.

Cada produto deverá possuir:
- Preço-base original do catálogo.
- Preço dinâmico de referência.
- Preço mínimo permitido.
- Preço máximo permitido.
O preço dinâmico deverá responder ao comportamento econômico real do Mercado.

Considerar:
- Vendas efetivamente concluídas.
- Volume negociado.
- Histórico recente.
- Diversidade de compradores e vendedores.
- Pressão de oferta e demanda.
- Disponibilidade de estoque.
- Ordens de compra.
Anúncios isolados e ordens canceladas não poderão determinar artificialmente o preço de referência.

Implementar proteções contra:
- Manipulação de preços.
- Negociações artificiais entre empresas relacionadas.
- Transações circulares.
- Esvaziamento patrimonial.
- Oscilações provocadas por volumes insignificantes.
- Manipulação em produtos de baixa liquidez.
As negociações entre partes relacionadas devem possuir influência reduzida ou excluída do cálculo de referência, conforme a solução técnica mais segura.

Preservar o preço-base original do catálogo para sistemas que dependam dele, incluindo rankings.

As restrições comerciais também deverão alcançar contratos privados de compra e venda de produtos, preservando contratos legítimos anteriormente celebrados e tratando explicitamente os casos de liquidação, leilão e outros regimes especiais aprovados.
2.5. Legislação comercial
As margens de preço serão configuráveis por categoria de produto.

O Legislativo poderá alterar as margens inferiores e superiores de:
- Categorias completas.
- Produtos específicos.
A legislação específica do produto prevalece sobre a da categoria.

As margens poderão ser assimétricas.

Durante o primeiro Bot Test, o Legislativo não poderá eliminar completamente os limites comerciais.

Implementar limites constitucionais de segurança e compatibilidade com os tetos de preços anteriormente previstos no design 11.

Os percentuais e fórmulas serão provisórios e deverão ser calibrados posteriormente.

Atualizar a interface para apresentar preços de referência, limites permitidos, histórico, tendências e explicações.
PARTE 3 — Alimentação e saúde pública
3.1. Financiamento hospitalar — P-02
O Prefeito determina a coparticipação dos pacientes entre 0% e 50% do custo da alimentação hospitalar.
- O paciente paga somente o que puder.
- O restante é financiado pelo poder público.
- Não criar dívidas médicas pessoais.
- Quanto maior a participação financeira efetivamente realizada pelo Município, maior o benefício correspondente de QoL.
- Evitar benefícios por serviços prometidos e não prestados.
3.2. Insuficiência financeira municipal
Quando o Município não puder financiar a assistência:
1. O Estado assume os custos necessários.
2. Na insuficiência estadual, a União assume os custos.
3. Os valores adiantados geram obrigações para o Município.
O Município perde o benefício correspondente de QoL enquanto depender da assistência emergencial.

Não criar dinheiro artificialmente para realizar os pagamentos.
3.3. Abastecimento hospitalar
- Abastecimento principal por contratos públicos de fornecimento.
- Compras emergenciais no Mercado varejista.
- Estoque hospitalar real e auditável.
- Consumo efetivo dos alimentos.
- Respeito à produção e circulação econômica existentes.
3.4. Reservas hospitalares
O Prefeito determina a quantidade desejada de dias de reserva alimentar dos hospitais, respeitando a capacidade física de armazenamento.

Implementar indicadores de cobertura, consumo e risco de desabastecimento.
3.5. Saúde e Nutrição — P-14
Manter provisoriamente a perda máxima de Saúde em 8.

Preservar a cesta alimentar inicial equivalente a três dias e as decisões anteriores de recuperação hospitalar.
PARTE 4 — Educação e escolas
4.1. Escolas públicas — P-10
- O Prefeito determina individualmente o orçamento de cada escola.
- Ciclo orçamentário de 30 dias.
- O orçamento não será automaticamente proporcional à quantidade de alunos.
- Preservar os pisos constitucionais de Educação.
- O Prefeito determina o salário do Diretor.
- O Diretor administra os recursos operacionais e determina os salários dos funcionários conforme as regras vigentes.
4.2. Universidade — P-08
O Prefeito determina os preços dos cursos universitários dentro de limites estabelecidos pela legislação nacional.

A arrecadação pertence ao Município da universidade.

Utilizar valores provisórios parametrizados.
4.3. Escolas particulares — P-09
Escolas particulares entram no primeiro Bot Test.
- Funcionam como empresas.
- Possuem conta financeira própria.
- Contratam funcionários.
- Cobram mensalidades conforme as regras anteriores.
- Estão sujeitas à inadimplência e falência.
- O proprietário exerce a função de Diretor e deverá cumprir os requisitos educacionais.
Em caso de fechamento da escola ou expulsão por inadimplência, o aluno será transferido automaticamente para uma escola pública com vagas, preservando integralmente seu progresso.

Permitir posterior transferência voluntária.
4.4. Qualidade e aprendizado — P-11
Implementar o efeito da qualidade escolar sobre o aprendizado de maneira configurável.

Preservar quatro modelos para avaliação futura:
Modelo	Multiplicador mínimo	Multiplicador máximo
A	0,80	1,20
B	0,50	1,50
C	0,25	2,00
D	1,00	1,50
Utilizar provisoriamente o modelo B durante o desenvolvimento.

O modelo definitivo dependerá de simulações comparativas.
4.5. Graduações — P-12
O primeiro Bot Test terá sete graduações:
1. Medicina.
2. Engenharia.
3. Direito.
4. Pedagogia.
5. Administração.
6. Economia.
7. Arquitetura.
Preservar as regras anteriormente aprovadas dos cursos existentes.
Pedagogia
Diploma obrigatório para exercer a profissão de professor em escolas públicas e particulares.
Administração
- Aumenta a capacidade administrativa do proprietário.
- Permite exercer cargos de administração em empresas de terceiros.
Economia
- Obrigatória para funções especializadas em Financeiras.
- Concede bônus de eficiência na administração dessas instituições.
- Preservar a implementação do sistema financeiro completo para a etapa futura já estabelecida.
Arquitetura
Profissionais obrigatórios para construções de alto padrão.

Arquitetos poderão atuar como funcionários permanentes ou profissionais autônomos contratados por projeto.
Engenharia
Preservar as atribuições existentes, incluindo bônus de eficiência nas construções e desenvolvimento futuro de projetos especiais.
4.6. Diretores escolares
Diretores de escolas públicas e particulares deverão possuir diploma de Pedagogia ou Administração.
4.7. Administradores empresariais
Implementar delegação configurável pelo proprietário.

Permissões individuais para:
- Contratação.
- Demissão.
- Definição de salários.
- Administração da produção.
- Administração de estoques.
- Compras.
- Vendas.
- Gerenciamento de anúncios.
Implementar limites financeiros, histórico auditável e revogação de permissões.

Transferência de propriedade, distribuição de lucros e decisões patrimoniais exclusivas permanecem sob autoridade do proprietário.

Esta decisão altera explicitamente as restrições anteriores de delegação.
4.8. Requisitos presidenciais
Diplomas aceitos para candidatura à Presidência:
- Medicina.
- Engenharia.
- Direito.
- Administração.
- Economia.
Pedagogia e Arquitetura permanecem fora dessa lista.
4.9. Evolução das escolas
Exigir:
- Investimento financeiro.
- Ampliação física por Construtora.
- Consumo de materiais.
- Qualidade mínima proporcional ao potencial atual da instituição.
- Média de qualidade dos últimos sete dias.
A perda posterior de qualidade não remove estrelas.

Percentuais provisórios.
4.10. Encerramento da fase escolar
A conclusão da fase escolar será automática após o período estabelecido.

Preservar a previsão de aproximadamente dois meses no servidor definitivo e a possibilidade de redução durante simulações.

Não exigir quantidade mínima de estudos ou skills para concluir essa fase.

A consequência de negligenciar os estudos será o menor desenvolvimento das habilidades.
PARTE 5 — Política e administração pública
5.1. Cenário político inicial — P-16
O primeiro Bot Test possuirá cidadãos com diferentes idades de conta e históricos compatíveis com a existência prévia da sociedade.

Preservar os requisitos eleitorais existentes.

Utilizar exclusivamente mecanismos explícitos e auditáveis de inicialização.
5.2. Administração provisória
Preservar a sucessão normal anteriormente estabelecida.

Quando não houver sucessor elegível e a administração permanecer vaga:
- Manter o último orçamento em execução.
- O Governador assume responsabilidades municipais essenciais.
- O Presidente assume responsabilidades estaduais essenciais.
O administrador provisório terá poderes limitados, sem autoridade para criar novos projetos discricionários, alterar políticas estruturais ou assumir novas dívidas discricionárias.
5.3. Presidência provisória
A Câmara dos Deputados elegerá um de seus membros para assumir provisoriamente a Presidência.

Prioridade para Deputados que cumpram os requisitos presidenciais.

Na ausência deles, qualquer Deputado em exercício poderá ser escolhido.

Preservar as regras específicas de deposição por ação militar.
5.4. Vacância federal completa
Na ausência de Presidente, substituto elegível e Deputados:
- Administração automática dos compromissos existentes.
- Eleições extraordinárias sucessivas.
- Nenhuma criação de governante NPC.
5.5. Inatividade política — D-13b
- Prazo máximo de sete dias de inatividade política.
- Avisos preventivos após três e cinco dias.
- Preservar os critérios de atividade administrativa relevante anteriormente aprovados.
- Governantes ativos no jogo permanecem no cargo quando não houver obrigações administrativas negligenciadas.
- Impedir que ações sem efeito administrativo sejam utilizadas artificialmente para evitar penalidades.
5.6. Progressão política — D-13a
Prefeitos, Governadores, Presidentes e Deputados recebem ganhos diários de Inteligência e Carisma.

Preservar a hierarquia e os critérios do design 06.

Utilizar valores provisórios fundamentados.
PARTE 6 — Economia pública e dívida
6.1. Conflitos de interesse
Governantes não podem comprar pessoalmente títulos emitidos pelo governo que administram.

A proibição não se estende automaticamente às empresas pertencentes ao governante.

Manter transparência e auditoria das transações relacionadas.
6.2. Inadimplência pública
- Bloquear novas emissões de títulos durante a inadimplência.
- Bloquear despesas discricionárias não essenciais.
- Preservar serviços essenciais.
- Implementar consequências políticas compatíveis com os mecanismos constitucionais existentes.
6.3. Responsabilidade política
Atribuir responsabilidade conforme as decisões individuais de cada governante durante seu mandato.

Separar a responsabilidade pela contratação da dívida daquela pela administração posterior da crise.

Preservar o histórico fiscal entre mandatos.
6.4. Limite de endividamento
Considerar:
- Arrecadação média dos últimos 90 dias.
- Capacidade de pagamento.
- Despesas obrigatórias.
- Dívidas existentes.
- Compromissos futuros.
- Limites estabelecidos pela legislação.
Implementar tratamento determinístico para governos sem 90 dias completos de histórico.
6.5. Juros e vencimentos — PROVISÓRIO
O governante emissor determina juros e vencimentos dentro dos limites estabelecidos pela legislação.

Existirão adicionalmente limites constitucionais de segurança que o Legislativo não poderá ultrapassar.

Utilizar como referência a proposta design/09b, respeitando as decisões superiores deste mandato.
6.6. Circulação monetária — P-17
Concluir os mecanismos de circulação e retorno de recursos públicos antes de alterar estruturalmente impostos e custos econômicos.

Priorizar:
- Educação.
- Saúde.
- Salários públicos.
- Obras.
- Contratos governamentais.
- Fornecimento de materiais.
- Remuneração militar.
- Pagamento de obrigações.
Preservar a possibilidade de governos incompetentes provocarem consequências econômicas negativas.

Não implementar redistribuição artificial automática apenas para melhorar os indicadores das simulações.
4. Decisões provisórias adicionais para desbloqueio
As decisões abaixo estão autorizadas para implementação e integração provisórias.
Construção e mercado imobiliário
- Aprovar provisoriamente as receitas e quantidades propostas em design/10b.
- Ativar o consumo de materiais nas construções.
- Consumo proporcional ao progresso, com conservação de recursos e arredondamento determinístico.
- Preservar as restrições de estrelas e dependências anteriormente aprovadas.
- Verificar novamente possíveis ciclos que impeçam a evolução inicial das empresas.
- Utilizar provisoriamente os parâmetros de avaliação de properties.params.VALUATION_*.
- Preservar avaliação objetiva e publicidade dos leilões.
- Impedir participação direta do governante responsável pelo leilão em benefício próprio.
- Aplicar às demais partes relacionadas as regras existentes de elegibilidade, identificação, transparência e auditoria.
Capital nacional
Implementar a capital nacional como campo explícito do cenário, conforme P-06.
Sistema militar
Autorizar provisoriamente a utilização das propostas de design/19a para:
- D-07.
- D-08.
- Custos militares.
- Treinamento.
- Equipamentos.
- Especialização.
- Capacidade.
- Milícias.
- Combate.
- Controle territorial.
- Resolução das ações militares.
- Demais parâmetros de balanceamento pendentes.
Preservar integralmente as decisões aprovadas no design 19.

Exigir provisoriamente cobertura financeira de sete dias de soldos para abertura de vagas militares, considerando os compromissos aplicáveis.

Implementar os sistemas militares restantes e suas integrações com política, economia, saúde, inventário, contratos e Bots.
Demais pendências
Revisar integralmente DECISOES_PENDENTES.md, TASK_QUEUE.md e os documentos de propostas associados.

Resolver provisoriamente as lacunas restantes que possam ser tratadas de maneira reversível e compatível com o design aprovado.

Não manter um sistema inteiro desligado exclusivamente porque falta um parâmetro quantitativo que possa ser configurado e revisado posteriormente.
5. Auditoria dos ensaios anteriores
Corrigir ou investigar as inconsistências detectadas pela auditoria independente.
5.1. Contagem de dias
Existem ensaios de dez dias registrando colapso no dia 11 e ensaios de doze dias registrando colapso no dia 13.

Investigar bots/compare.py, coleta de indicadores, relógio e inclusão das observações iniciais e finais.
5.2. Jogadores sem saída
O ensaio com 40 jogadores hospitalizados e nenhuma capacidade comercial terminou com zero jogadores classificados como sem saída.

Separar indicadores de:
- Incapacidade financeira.
- Ausência de produtos.
- Indisponibilidade comercial.
- Incapacidade física.
- Falta de acesso aos serviços públicos.
- Impossibilidade sistêmica de recuperação.
5.3. Colapso econômico
Distinguir:
- Crise temporária.
- Desabastecimento localizado.
- Crise sistêmica.
- Colapso econômico persistente.
Não classificar uma sociedade como sustentável exclusivamente por ausência de erros técnicos.
5.4. Integridade dos resultados
Garantir que os relatórios apresentem:
- Custos públicos brutos.
- Reembolsos.
- Custos públicos líquidos.
- População efetivamente simulada.
- Duração efetiva.
- Sementes utilizadas.
- Parâmetros experimentais.
- Interrupções.
- Auditorias efetivamente concluídas.
6. Desenvolvimento dos Bots
Continuar o desenvolvimento do sistema de aprendizado e comportamento.

Investigar:
- Excesso de ações de estudo.
- Baixa utilização de contratos.
- Trocas de produção prejudiciais à cadeia econômica.
- Empresas abandonadas.
- Baixa priorização de necessidades básicas.
- Planejamento financeiro.
- Administração de estoques.
- Comportamentos repetitivos.
- Convergência excessiva entre arquétipos.
- Possíveis distorções no sistema de recompensas.
Preservar diversidade comportamental.

Os Bots deverão utilizar os mesmos sistemas, informações, restrições e ações disponíveis aos humanos.

Não criar vantagens econômicas recorrentes, conhecimento privilegiado ou recursos artificiais para compensar decisões ruins.
7. Interface e experiência do jogador
Avançar também na conclusão da interface de todas as mecânicas implementadas.

Priorizar:
- Navegação.
- Informações contextuais.
- Páginas de detalhes.
- Histórico econômico.
- Gráficos.
- Mercado e filtros.
- Administração empresarial.
- Funcionários e permissões.
- Escolas e universidades.
- Orçamentos públicos.
- Contratos.
- Política.
- Leis.
- Sistemas militares.
- Saúde.
- Notificações.
- Explicações de cálculos.
- Motivos de recusas de ações.
- Experiência introdutória.
Verificar se um jogador consegue utilizar efetivamente os sistemas sem depender de comandos administrativos ou conhecimento interno do código.
8. Desempenho e escalabilidade
Continuar as otimizações para suportar pelo menos 1.000 Bots no relógio acelerado.

A última medição reportou aproximadamente 85 decisões por segundo diante de uma necessidade estimada de 92.

Buscar margem operacional adicional.

Investigar processamento paralelo, consultas, contenção, memória, armazenamento, ticks, aprendizado e geração de relatórios.

Preservar a funcionalidade de checkpoints em disco para ensaios longos.

Não sacrificar integridade econômica ou consistência das regras para melhorar desempenho.
9. Simulações finais
Quando os sistemas econômicos e sociais relevantes estiverem suficientemente integrados, avançar para simulações progressivamente mais longas.
População	Duração desejada
40 Bots	90 dias
100 Bots	180 dias
250 Bots	180 dias
500 Bots	Conforme capacidade
1.000 Bots	Conforme capacidade
Quando viável, realizar também ensaios que ultrapassem 365 dias de jogo.

Comparar diferentes configurações de:
- Capital inicial.
- Qualidade escolar.
- Margens comerciais.
- Capacidade automática de venda.
- Capacidade administrativa.
- Tributação.
- Despesas governamentais.
- Aprendizado.
- Distribuição populacional.
Executar situações de estresse econômico, político, alimentar e empresarial.

Utilizar múltiplas sementes e configurações reproduzíveis.

Caso existam limitações computacionais, registrar os resultados efetivamente obtidos e preservar as ferramentas para execução posterior.

Essas simulações continuam sendo experimentais. O início oficial do Bot Test permanece sujeito à autorização específica do Game Director.
10. Autonomia de execução
Permanecem autorizados:
- Implementações.
- Correções.
- Refatorações.
- Criação de branches.
- Commits.
- Pushes normais.
- Criação e atualização de PRs.
- Merges validados.
- Migrations.
- Testes.
- Auditorias.
- Atualizações documentais.
- Implementação de decisões provisórias dentro deste mandato.
Continuam proibidos:
- Force push.
- Reescrita de históricos publicados.
- Descarte de trabalho existente.
- Operações destrutivas sobre ambientes persistentes.
- Publicação externa do jogo.
- Início oficial do Bot Test.
- Alterações que contrariem decisões aprovadas fora das modificações explícitas deste mandato.
Execute as suítes completas em PostgreSQL e SQLite nos principais marcos de integração e no estado final integrado.
11. Continuidade e documentação
Mantenha atualizados:
- TASK.md
- TASK_QUEUE.md
- CHANGELOG_DEV.md
- DECISOES_PENDENTES.md
- AI_CONTINUITY_GUIDE.md
- Documentos de design.
- Registro de decisões provisórias.
- Relatórios técnicos.
Diferencie claramente:
- Decisões aprovadas pelo Game Director.
- Decisões provisórias autorizadas neste mandato.
- Parâmetros de balanceamento.
- Escolhas técnicas.
- Pendências genuínas.
Publique checkpoints frequentes.

Em caso de compactação de contexto ou reconstrução do ambiente, recupere o estado pelos documentos persistidos e continue automaticamente.
12. Critérios de encerramento
Não encerre a sessão simplesmente porque terminou uma fase ou um conjunto de tarefas.

Continue trabalhando enquanto houver qualquer atividade significativa autorizada e tecnicamente executável.

Ao encontrar uma pendência:
1. Verifique se a decisão já existe no histórico.
2. Verifique se este mandato a resolve.
3. Adote uma solução provisória quando autorizado.
4. Registre a pendência residual.
5. Avance para a próxima tarefa.
Não solicite confirmações operacionais intermediárias.

Não interrompa o desenvolvimento para apresentar propostas individualmente.

Somente encerre quando:
- Todo o trabalho possível estiver concluído.
- Existir impedimento técnico global.
- Todas as tarefas restantes envolverem decisões estruturais incompatíveis com a autonomia concedida.
- Forem atingidos os limites reais da plataforma.
13. Relatório final
Ao encerrar, publique um relatório técnico completo no GitHub e apresente um resumo executivo em português contendo:
1. Estado inicial e final do projeto.
2. Implementações concluídas.
3. Sistemas parcialmente implementados.
4. PRs e commits.
5. Correções e auditorias.
6. Resultados dos testes.
7. Desempenho.
8. Simulações efetivamente realizadas.
9. Decisões aprovadas aplicadas.
10. Todas as decisões provisórias adotadas.
11. Divergências encontradas na documentação.
12. Pendências que ainda exigem o Game Director.
13. Avaliação de prontidão para o Bot Test.
14. Ponto exato de retomada.
15. Motivo objetivo do encerramento.
As decisões provisórias deverão ser apresentadas de forma que o Game Director possa aprová-las, modificá-las ou rejeitá-las posteriormente, sem precisar reconstruir todo o histórico do desenvolvimento.
INSTRUÇÃO FINAL
Inicie imediatamente.

Você possui autonomia para desenvolver, integrar, testar, corrigir e publicar no repositório todo o escopo autorizado acima.

A prioridade é concluir a implementação funcional do Polis, preservando as decisões originais e mantendo os parâmetros ajustáveis para posterior balanceamento.

Não aguarde minha presença.

Não interrompa a execução para solicitar decisões rotineiras.

Não limite a sessão a uma quantidade predeterminada de tarefas ou PRs.

Enquanto existir trabalho significativo disponível, continue desenvolvendo.