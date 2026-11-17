# Relatório — Trabalho 2: Sebo na AWS

**Disciplina:** Distribuição e Concorrência  
**Período:** 2026.2  
**Projeto:** Sistema de consulta de livros, controle de estoque, registro de vendas e notificações por e-mail na AWS  
**Integrantes:** preencher com os nomes do grupo  
**Integrante 1:** Maria Eduarda da Fonseca Gonçalves Santos - 2212985  
**Integrante 2:** Mayara Ramos Damazio - 221833  
**Conta AWS Academy utilizada:** Mayara Damazio

---

## 1. Introdução

Este trabalho consiste no desenvolvimento de uma aplicação para uma livraria do tipo **sebo**, utilizando serviços da Amazon Web Services (AWS). O objetivo é permitir que clientes consultem a disponibilidade de livros e recebam notificações por e-mail, enquanto colaboradores gerenciam o catálogo, as reposições e as vendas.

O sistema atende aos dois cenários previstos no enunciado:

- **Livro disponível:** o cliente informa o título e o e-mail e recebe uma notificação para comparecer à livraria e efetivar a compra.
- **Livro indisponível:** o interesse do cliente é registrado e, quando o livro é reposto pelo colaborador, uma nova notificação é publicada.

A aplicação foi organizada com uma interface web em **Flask**, quatro funções **AWS Lambda**, três tabelas **Amazon DynamoDB** e um tópico **Amazon SNS**. As quatro funções foram desenvolvidas e, conforme os testes realizados pelo grupo, o sistema está funcionando.

## 2. Arquitetura do sistema

A interface web é executada pelo Flask. O navegador envia formulários ao servidor Flask, que faz requisições HTTP às **Function URLs** das Lambdas. As funções acessam o DynamoDB e, quando necessário, publicam mensagens no tópico SNS `sebo-avisos`. O SNS distribui os e-mails às assinaturas confirmadas que correspondam ao filtro configurado.

```mermaid
flowchart LR
    C[Cliente] --> F[Aplicação Flask]
    K[Colaborador] --> F
    F -->|POST| L1[Lambda solicitarLivro]
    F -->|POST| L2[Lambda cadastrarLivro]
    F -->|POST| L3[Lambda registrarVenda]
    F -->|GET| L4[Lambda listarEstoque]
    L1 --> D[(DynamoDB)]
    L2 --> D
    L3 --> D
    L4 --> D
    L1 --> S[SNS: sebo-avisos]
    L2 --> S
    S --> E[E-mails dos assinantes]
```

### 2.1. Serviços utilizados

| Serviço / tecnologia | Responsabilidade |
| --- | --- |
| Flask e templates HTML/Jinja2 | Interfaces e rotas HTTP do cliente e do colaborador |
| AWS Lambda | Execução independente das quatro operações do sistema |
| Amazon DynamoDB | Persistência dos livros, dos interesses e das vendas |
| Amazon SNS | Publicação das notificações por e-mail |
| AWS IAM (`LabRole`) | Permissões de execução das funções no ambiente AWS Academy |
| GitHub Codespaces | Ambiente utilizado para executar o Flask durante a integração |

### 2.2. Organização dos arquivos

```text
sebo/
├── app.py
└── templates/
    ├── base.html
    ├── cliente.html
    └── colaborador.html
```

- `app.py`: inicialização da aplicação Flask, rotas e chamadas HTTP às Lambdas.
- `base.html`: layout compartilhado, estilos CSS e mensagens de retorno.
- `cliente.html`: formulário para solicitar um livro, informando título e e-mail.
- `colaborador.html`: formulários de cadastro/reposição e venda, além da tabela de estoque.

> **Nota:** os códigos das quatro Lambdas são mantidos no console da AWS e **não foram anexados junto aos quatro arquivos do Flask** usados como base deste README. Suas responsabilidades e estratégias abaixo descrevem a implementação desenvolvida e testada ao longo do projeto.

## 3. Modelo de dados — DynamoDB

Foram utilizadas três tabelas. Como o DynamoDB é NoSQL, os atributos não-chave são armazenados diretamente nos itens, sem necessidade de declaração prévia de todas as “colunas”.

| Tabela | Chave de partição | Chave de classificação | Dados utilizados |
| --- | --- | --- | --- |
| `livros` | `id_livro` (String) | — | `nome`, `autor`, `ano` (opcional), `estoque` |
| `Interesses` | `id_livro` (String) | `email` (String) | Pares livro–cliente que aguardam reposição |
| `Vendas` | `id_venda` (String) | — | `id_livro`, `data`, `email` (opcional) |

**Decisão de modelagem:** a tabela `Interesses` guarda apenas clientes ainda aguardando. Após a publicação bem-sucedida do aviso de reposição no SNS, a Lambda de cadastro remove o item correspondente. Portanto, não foi necessário armazenar o atributo `status` nessa tabela.

**Busca de títulos:** optou-se por manter somente `nome` no registro do livro. As Lambdas percorrem os resultados de `scan()` com paginação e usam `.lower()` em Python para comparar o título sem diferenciar maiúsculas e minúsculas. Essa abordagem é simples e adequada ao catálogo reduzido da demonstração, mas não é a mais eficiente para tabelas grandes.

## 4. Metodologia e implementação

### 4.1. `solicitarLivro`

Recebe `titulo` e `email` da rota principal do Flask. A função procura o livro no DynamoDB e verifica `estoque`:

- Se `estoque > 0`, publica uma mensagem no SNS para o e-mail inscrito correspondente e retorna `status: "disponivel"`.
- Se `estoque = 0`, insere o par `id_livro` e `email` em `Interesses` e retorna `status: "indisponivel"`.
- Se não encontrar livro compatível, retorna uma resposta de erro.

A solicitação **não registra uma venda nem reduz o estoque**: a compra é efetivada posteriormente na livraria.

### 4.2. `cadastrarLivro`

Recebe `nome`, `autor`, `ano` e `estoque` do formulário do colaborador. Quando o livro ainda não está cadastrado, a função cria um item com `id_livro` gerado. Quando já existe um registro correspondente ao título e ao autor, acrescenta a quantidade recebida ao estoque utilizando `UpdateItem` com a expressão `ADD`.

Se a quantidade anterior era zero, a função busca os itens de `Interesses` com o mesmo `id_livro`, publica avisos de reposição no SNS e remove os interesses após as publicações aceitas. O número de publicações processadas é retornado no campo `clientes_avisados`.

### 4.3. `registrarVenda`

Recebe `titulo` e, opcionalmente, `email`. Identifica o livro e registra **uma venda por operação**, com um novo `id_venda` e a data da transação. A baixa de uma unidade no estoque e a criação do item em `Vendas` são executadas por **`TransactWriteItems`**.

A transação condiciona a redução do estoque à existência do livro e à disponibilidade de pelo menos uma unidade. Dessa forma, a venda não é registrada se a baixa não puder ser concluída, e não se permite estoque negativo pela operação de venda.

Para reduzir ambiguidades, a busca prioriza correspondências exatas; se uma busca parcial produzir mais de um candidato, a função solicita um título mais específico.

### 4.4. `listarEstoque`

Realiza `scan()` paginado na tabela `livros`, ordena os itens alfabeticamente pelo título e devolve uma lista JSON contendo `id_livro`, `nome`, `autor`, `ano` e `estoque`. A página `/colaborador` usa essa resposta para montar a tabela de livros e as sugestões de títulos dos formulários.

### 4.5. Notificações com SNS

Foi utilizado **um único tópico SNS**, `sebo-avisos`, para os dois tipos de mensagem:

1. Disponibilidade imediata de um livro solicitado.
2. Aviso de reposição de um livro que estava esgotado.

As assinaturas de e-mail são realizadas e confirmadas no SNS. Os envios incluem o atributo de mensagem `email`; cada assinatura pode ter uma política de filtro com o endereço correspondente, evitando que receba mensagens destinadas a outras assinaturas.

**Importante:** a aceitação de `sns.publish()` não comprova a entrega do e-mail na caixa de entrada. Além disso, uma alteração manual no DynamoDB não dispara, nesta arquitetura, o aviso de reposição: essa operação deve ocorrer pela função `cadastrarLivro`.

## 5. Interfaces e rotas da aplicação

| Rota Flask | Método | Função |
| --- | --- | --- |
| `/` | GET | Exibe o formulário de solicitação do cliente |
| `/` | POST | Envia título e e-mail à `solicitarLivro` |
| `/colaborador` | GET | Consulta `listarEstoque` e exibe o painel do colaborador |
| `/colaborador/cadastrar` | POST | Envia cadastro ou reposição à `cadastrarLivro` |
| `/colaborador/vender` | POST | Envia a venda à `registrarVenda` |

O Flask utiliza `requests` para comunicar-se com as Function URLs e apresenta os retornos ao usuário por meio de mensagens `flash`.

## 6. Instalação e execução

### 6.1. Pré-requisitos

- Python e acesso à internet.
- Dependências Python: `flask` e `requests`.
- Recursos AWS criados na região correspondente, com DynamoDB, SNS e as quatro Lambdas operacionais.
- Function URLs das quatro Lambdas e permissões de execução configuradas.

### 6.2. Recursos na AWS

1. Criar as tabelas `livros`, `Interesses` e `Vendas` com as respectivas chaves descritas na seção 3.
2. Criar o tópico SNS `sebo-avisos`, inscrever os endereços de teste e confirmar as inscrições.
3. Configurar filtros de assinatura por atributo de mensagem `email`.
4. Criar `solicitarLivro`, `cadastrarLivro`, `registrarVenda` e `listarEstoque`, usando o runtime Python escolhido no laboratório e a função de execução `LabRole`.
5. Configurar a variável de ambiente `TOPIC_ARN` nas Lambdas `solicitarLivro` e `cadastrarLivro`.
6. Publicar o código das funções, criar as Function URLs e testar cada uma no console da AWS.

### 6.3. Executar o Flask

Com `app.py` e a pasta `templates/` no mesmo diretório, instalar as dependências:

```bash
python -m pip install flask requests
```

Configurar no início de `app.py` as quatro Function URLs correspondentes a `URL_SOLICITAR`, `URL_CADASTRAR`, `URL_VENDA` e `URL_ESTOQUE`, substituindo os valores de exemplo pelos endereços do ambiente AWS utilizado.

Em seguida:

```bash
python app.py
```

Em execução local, acessar `http://127.0.0.1:5000/`. No GitHub Codespaces, abrir o endereço encaminhado da **porta 5000**, mantendo-a privada durante os testes.

> **Segurança:** os arquivos anexados contêm URLs reais diretamente no `app.py`. Para publicar o projeto em um repositório aberto, recomenda-se remover essas URLs do código versionado, passá-las por variáveis de ambiente e proteger as funções que alteram dados. O `secret_key` fixo e o `debug=True` também são configurações de desenvolvimento.

## 7. Operação do sistema

### 7.1. Cliente

1. Acessar `/`.
2. Informar o título do livro e um endereço de e-mail inscrito no tópico SNS.
3. Clicar em **Solicitar livro**.
4. Se houver estoque, receber a orientação de comparecer à livraria; se não houver, o interesse fica registrado para aviso futuro.

### 7.2. Colaborador

1. Acessar `/colaborador` para consultar o estoque.
2. Em **Cadastrar ou repor livro**, informar título, autor, ano (opcional) e quantidade recebida.
3. Em **Registrar venda**, informar o título e, se necessário, o e-mail do cliente.
4. Conferir as mensagens de confirmação e a atualização da lista de estoque.

## 8. Diagramas de sequência

### 8.1. Solicitação de livro disponível

```mermaid
sequenceDiagram
    actor Cliente
    participant F as Flask
    participant L as solicitarLivro
    participant D as DynamoDB
    participant S as SNS
    Cliente->>F: Envia título e e-mail
    F->>L: POST JSON
    L->>D: Consulta livros
    D-->>L: Livro com estoque positivo
    L->>S: Publica aviso com atributo email
    L-->>F: status = disponivel
    F-->>Cliente: Exibe confirmação
    S-->>Cliente: Notificação por e-mail
```

### 8.2. Livro esgotado, interesse e reposição

```mermaid
sequenceDiagram
    actor Cliente
    actor Colaborador
    participant F as Flask
    participant L1 as solicitarLivro
    participant L2 as cadastrarLivro
    participant D as DynamoDB
    participant S as SNS
    Cliente->>F: Solicita livro sem estoque
    F->>L1: POST título e e-mail
    L1->>D: Consulta livros e grava interesse
    L1-->>F: status = indisponivel
    F-->>Cliente: Informa lista de espera
    Colaborador->>F: Registra reposição
    F->>L2: POST dados do livro
    L2->>D: Incrementa estoque
    L2->>D: Consulta interesses por id_livro
    L2->>S: Publica aviso para cada interessado
    L2->>D: Remove interesses publicados
    L2-->>F: clientes_avisados
    S-->>Cliente: E-mail de reposição
```

### 8.3. Registro de venda

```mermaid
sequenceDiagram
    actor Colaborador
    participant F as Flask
    participant L as registrarVenda
    participant D as DynamoDB
    Colaborador->>F: Registra venda
    F->>L: POST título e e-mail opcional
    L->>D: Consulta o livro
    L->>D: Transação: reduz estoque e insere venda
    alt Transação concluída
        D-->>L: Sucesso
        L-->>F: venda_registrada
    else Sem estoque ou transação rejeitada
        D-->>L: Falha
        L-->>F: Erro
    end
    F-->>Colaborador: Exibe resultado
```

## 9. Testes e resultados

Os testes realizados pelo grupo indicaram que as quatro Lambdas foram implantadas e executadas com sucesso, e que a aplicação integrada funcionou. A tabela abaixo resume os cenários e comportamentos verificados durante o desenvolvimento.

| Cenário | Resultado esperado / observado |
| --- | --- |
| Buscar livro cadastrado com variação de maiúsculas/minúsculas | Livro identificado pelo título |
| Solicitar livro em estoque | Retorno `disponivel` e publicação do e-mail SNS |
| Solicitar livro esgotado | Retorno `indisponivel` e registro em `Interesses` |
| Repor livro previamente esgotado | Aumento de estoque, publicação do aviso e remoção do interesse |
| Registrar venda | Novo item em `Vendas` e redução do estoque em uma unidade |
| Listar estoque | Retorno dos livros em JSON para a interface do colaborador |
| Comunicação Flask–Lambda | Requisições às Function URLs e apresentação de mensagens nas páginas |

**Observação de evidências:** o grupo informou que a integração foi testada e está funcionando. Capturas de tela, saídas do console AWS e resultados detalhados podem ser anexados à entrega para documentar os testes. Não foram fornecidas medições de desempenho nem um teste automatizado de concorrência; por isso, não se afirmam resultados quantitativos desses tipos.

## 10. Decisões de projeto e limitações

- **Quatro Lambdas:** separação das responsabilidades de consulta, cadastro/reposição, venda e listagem.
- **Compra presencial:** o aviso de disponibilidade não reduz o estoque; somente `registrarVenda` o faz.
- **Transações de venda:** a baixa de estoque e o registro em `Vendas` são agrupados em uma operação atômica.
- **Busca parcial:** `scan()` e `.lower()` dispensam o atributo duplicado `nome_busca`, mas têm custo crescente com o tamanho do catálogo. Além disso, buscas ambíguas precisam ser tratadas em todas as operações; a `registrarVenda` já contém uma proteção para esse caso.
- **SNS:** um único tópico atende aos dois eventos, com filtros por e-mail. O destinatário precisa ter uma assinatura confirmada.
- **Interesses pendentes:** a remoção após a publicação simplifica o banco, mas não mantém histórico de notificações e não garante entrega do e-mail.
- **Falhas parciais na reposição:** o incremento de estoque, a publicação no SNS e a remoção de interesses não formam uma única transação distribuída; uma falha intermediária pode exigir reconciliação manual.
- **Cadastros simultâneos:** a busca seguida de inserção não assegura unicidade absoluta para livros com mesmo título e autor.
- **Vendas repetidas:** cada chamada bem-sucedida de `registrarVenda` cria uma venda; não há proteção completa contra repetição acidental da mesma requisição.
- **Segurança:** as Function URLs com autenticação `NONE`, a ausência de autenticação na área do colaborador, a chave de sessão fixa e o modo de depuração são limitações conhecidas do protótipo; não correspondem a uma configuração recomendada para produção.

## 11. Conclusão

O trabalho resultou em uma aplicação web de sebo integrada a serviços de nuvem da AWS, com consultas de disponibilidade, cadastro e reposição de livros, registro transacional de vendas e notificações por e-mail. A divisão em quatro Lambdas permitiu separar responsabilidades e testar as operações individualmente antes da integração pelo Flask.

A solução também permitiu aplicar conceitos relevantes de **Distribuição e Concorrência**, como comunicação entre serviços, consistência do estoque, atualizações atômicas e processamento de notificações. Para uma evolução futura, seriam prioritárias a autenticação das operações administrativas, a revisão do tratamento de buscas ambíguas, a idempotência e a recuperação de falhas nas notificações.

## 12. Referências

- Enunciado **Segundo Trabalho de Distribuição e Concorrência — 2026/2**, disponibilizado pelo professor.
- Material da disciplina sobre AWS Lambda, DynamoDB e SNS.
- [AWS Lambda — documentação](https://docs.aws.amazon.com/lambda/)
- [Amazon DynamoDB — documentação](https://docs.aws.amazon.com/amazondynamodb/)
- [Transações do DynamoDB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
- [Amazon SNS — documentação](https://docs.aws.amazon.com/sns/)
- [Flask — documentação](https://flask.palletsprojects.com/)

---
