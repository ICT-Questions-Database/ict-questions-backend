# ICT Questions

## Como rodar o backend com Docker

### 1. Clone o repositório
```bash
git clone git@github.com:ICT-Questions-Database/ict-questions-backend.git
cd ict-questions-backend/
```

### 2. Crie os arquivos de ambiente
```bash
cp .env.example .env
cp .env.example .env.docker
```

### 3. Preencha o .env e o env.docker
Preencha os arquivos .env e .env.docker completos

### 4. Suba os containers
```bash
docker compose up --build
```

## Política de senhas

Cadastro e recuperação aplicam os mesmos validadores do Django. A senha precisa ter pelo menos oito caracteres, uma letra maiúscula e um caractere especial aceito. Senhas comuns, inteiramente numéricas ou muito semelhantes aos atributos da conta podem ser recusadas. A mudança vale para novas senhas e preserva o login das contas existentes.

## Confirmação de e-mail

O backend aplica as migrations ao iniciar pelo Docker Compose. A API e o worker precisam usar o mesmo banco, `SECRET_KEY`, broker e configurações de e-mail.

1. `POST /api/v1/auth/register/` cria uma conta inativa. Depois que a transação é confirmada, o Celery envia um código para o e-mail cadastrado.
2. `POST /api/v1/auth/verify-email/` recebe `{"token": "<código recebido>"}`. O HTTP 200 confirma o endereço. O código é de uso único e o HTTP 400 indica código inválido, usado ou expirado.
3. Para solicitar outro código, envie `{"email": "aluno@example.com"}` a `POST /api/v1/auth/resend-verification/`. O HTTP 202 é o mesmo para qualquer endereço válido. Apenas contas inativas ainda sem confirmação recebem o envio. Um novo envio substitui o código anterior.

A confirmação registra `email_verified_at` e mantém a conta inativa até aprovação administrativa. Contas já ativas mantêm o acesso e a migração preserva datas de confirmação desconhecidas como nulas.

| Configuração | Padrão | Uso |
|---|---:|---|
| `EMAIL_VERIFICATION_TTL_SECONDS` | 86400 | Validade do código |
| `EMAIL_VERIFICATION_COOLDOWN_SECONDS` | 60 | Intervalo entre envios para a mesma conta |

Para desenvolvimento local, use `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` e consulte a saída do worker. Trate o código como segredo. Em produção, configure SMTP e remetente. Se o broker estiver indisponível, o cadastro é preservado e a falha fica no log da API. Solicite reenvio após a recuperação. O worker faz até três novas tentativas em caso de falha de transporte do e-mail.

## Aprovação administrativa de contas

As rotas abaixo exigem um token de acesso de uma conta ativa com `is_staff=True`. Para criar o primeiro administrador em um ambiente novo, use `docker compose exec backend uv run src/manage.py createsuperuser`.

| Método | Rota | Comportamento |
|---|---|---|
| GET | `/api/v1/users/pending/` | Lista paginada em ordem de confirmação, apenas com e-mail confirmado |
| GET | `/api/v1/users/rejected/` | Lista paginada das rejeições mais recentes primeiro |
| POST | `/api/v1/users/{id}/approve/` | Aprova um cadastro pendente e libera o login |
| POST | `/api/v1/users/{id}/reject/` | Mantém o cadastro inativo e registra a rejeição |

Para decidir sobre um cadastro pendente, envie um objeto JSON vazio. Para reverter uma rejeição, envie `{"expected_status":"rejected"}` à rota de aprovação. Sem essa indicação, uma aprovação atrasada não substitui uma rejeição. A API retorna HTTP 409 para e-mail não confirmado ou estado incompatível. Uma conta aprovada e posteriormente desativada não volta à fila.

A decisão grava o último responsável e a data. O Celery agenda a notificação após a confirmação da transação. Se o broker estiver indisponível, a decisão permanece salva e a falha de agendamento fica no log da API.

A migração preserva o acesso das contas ativas existentes e não preenche datas de confirmação ou revisão desconhecidas. Contas antigas inativas começam pendentes e só aparecem na fila com e-mail confirmado. O provisionamento interno com `create_user(is_active=True)` é reservado a contas de confiança e define aprovação por padrão. O cadastro público não aceita campos administrativos.

## Recuperação de senha

As duas rotas são públicas e aceitam JSON. Não é necessário apresentar um JWT.

1. Envie `{"email":"aluno@example.com"}` a `POST /api/v1/auth/forgot-password/`. A API responde HTTP 202 para qualquer endereço válido. O worker só envia e-mail para conta ativa, aprovada e com senha utilizável, inclusive contas antigas já ativas. A resposta não confirma a entrega.
2. Copie o código recebido e envie o corpo abaixo a `POST /api/v1/auth/reset-password/`.

```json
{
  "email": "aluno@example.com",
  "token": "<código recebido>",
  "new_password": "<nova senha>"
}
```

O HTTP 200 indica que a senha mudou. Faça login novamente. A operação invalida os tokens JWT de acesso e renovação daquela conta. Tokens anteriores à migração pertencem à versão zero e continuam válidos até expirar ou até a primeira redefinição da conta.

A nova senha passa pelos validadores de senha do Django. Uma senha recusada retorna HTTP 400 e preserva o código. Códigos inválidos, substituídos, usados ou expirados também retornam HTTP 400. A recuperação não ativa contas nem altera a aprovação administrativa.

| Configuração | Padrão em segundos | Uso |
|---|---:|---|
| `PASSWORD_RESET_TIMEOUT` | 3600 | Validade do código de uso único |
| `PASSWORD_RESET_COOLDOWN_SECONDS` | 60 | Intervalo entre envios para a mesma conta |

Um novo envio substitui o código anterior. As duas rotas compartilham um limite de 20 requisições por minuto por IP (HTTP 429). O cache padrão do Django é local ao processo. Para compartilhar o limite entre réplicas, configure um cache comum.

Aplique a migração `users.0004_password_recovery` e atualize todas as instâncias da API e do worker. O worker precisa do mesmo banco, chave de assinatura e configuração de prazo da API. Se a publicação na fila falhar, a API registra o erro e será necessário pedir outro envio após a recuperação do broker.

## Tipos de questão e gabarito

Use `question_type` e `has_answer_key` ao criar uma questão em `POST /api/v1/questions/`.

```json
{
  "text": "Is TCP connection-oriented?",
  "track": "network",
  "level": "hcia",
  "question_type": "true_false",
  "has_answer_key": true
}
```

| Tipo | Alternativas | Corretas com gabarito |
|---|---|---|
| `single_answer` | 4 | 1 |
| `multiple_answer` | 4 | 2 a 4 |
| `true_false` | True e False | 1 |

O cadastro inicia uma questão pendente. Para enviar tudo de uma vez, veja [Submissões integradas](#submissões-integradas). Sem o campo `alternatives`, permanece disponível a criação por etapas. Para `true_false`, a API cria as duas opções sem marcação. Use `PATCH /api/v1/questions/alternatives/{id}/` com `{"is_correct": true}` para indicar a correta. Para os demais tipos, envie cada item a `POST /api/v1/questions/alternatives/` com `question`, `text` e `is_correct`. A API atribui a posição automaticamente.

Uma pendência pode ficar incompleta durante a montagem. O texto de cada opção deve ser distinto, desconsiderando espaços externos e caixa. Sem gabarito, nenhuma alternativa pode ser marcada como correta. Alterações em alternativas de questões aprovadas devem preservar a quantidade e o gabarito válidos. Não é possível mover uma alternativa entre questões.

A listagem aceita filtros como `?question_type=single_answer&question_type=multiple_answer&has_answer_key=true`. Para compatibilidade, a API ainda aceita e retorna `has_answer` e `has_multiple_answers`. Os campos novos têm precedência. O indicador legado de múltiplas respostas não distingue verdadeiro/falso de resposta única. O peso antigo é preservado e assume 1 quando omitido.

### Migração de questões existentes

As migrations 0005 e 0006 renomeiam os campos de gabarito e datas, preservam as relações e ordenam as alternativas por ID. A classificação usa o indicador de múltiplas respostas. Somente pares com os textos True e False e sem o indicador múltiplo tornam-se `true_false`. Questões aprovadas inconsistentes e registros com estado desconhecido voltam para a fila de revisão. As rejeições são preservadas.

Antes de aplicar em um banco existente, faça backup e verifique a fila após a migração. A reversão recompõe os indicadores antigos, mas não restaura a grafia original da track e do nível nem o estado anterior dos registros encaminhados à revisão. Para a fixture legada de Computing, use o comando de importação descrito abaixo.

## Evidências privadas e justificativas

A partir da migration `questions.0007_alternative_evidence`, o banco de questões retorna o campo textual `alternatives[].explanation`. Somente administradores podem definir o texto e incluir nele as URLs pertinentes. Validar uma evidência não publica automaticamente o seu conteúdo. Uma alternativa pode ter justificativa validada sem URL pública.

**Mudança de acesso.** A rota `correct-answers-source/` deixa de fornecer as fontes brutas das questões aprovadas aos estudantes. O administrador vê todas as evidências. Um estudante pode enviar, consultar, substituir e excluir apenas suas próprias evidências em questões de sua autoria que estejam pendentes, rejeitadas ou com alterações solicitadas. Um registro fora desse escopo não aparece na listagem e retorna 404 no detalhe, inclusive no download.

Todas as rotas abaixo usam o prefixo `/api/v1/questions/` e exigem autenticação.

| Método | Caminho | Uso |
|---|---|---|
| POST | `correct-answers-source/` | Uma evidência por envio, repetível para a mesma alternativa |
| GET | `correct-answers-source/?question_id=42` | Listar evidências privadas de uma questão |
| GET, PATCH, PUT, DELETE | `correct-answers-source/{id}/` | Consultar, substituir ou excluir. A alternativa não pode mudar |
| GET | `correct-answers-source/{id}/image/` | Baixar o arquivo pela rota autenticada |
| POST | `correct-answers-source/{id}/review/` | Administrador envia `{"status":"validated"}` ou `{"status":"rejected"}` |
| PUT | `alternatives/{id}/explanation/` | Administrador envia `{"explanation":"Explanation in English. https://example.org/reference"}` ou texto vazio para retirar a justificativa |

Para URL, envie `{"alternative":123,"source":"https://example.org/reference"}`. Para imagem, use `multipart/form-data` com os campos `alternative` e `image`. Envie somente uma URL HTTP(S) ou uma imagem por vez. Ao substituir o conteúdo, a evidência volta a `pending` e o responsável passa a ser quem fez o novo envio. As URLs antigas mantêm seus IDs e vínculos, sem aprovação ou autoria presumida.

As imagens ficam no PostgreSQL e não possuem URL pública. A listagem omite os bytes. O Pillow verifica o formato real, com limite de 5 MiB e 16 megapixels por imagem estática PNG, JPEG ou WebP. Inclua o espaço dos arquivos no dimensionamento dos backups. Reverter a migration remove os campos de imagem, revisão e justificativa. Faça backup antes de reverter.

O envio de evidências é opcional. Para ter conteúdo suficiente para estudo, a questão deve estar aprovada, ter gabarito consistente e texto validado em cada alternativa correta. Alterar o texto ou a correção de uma alternativa remove sua justificativa. Alterar o enunciado, o tipo ou a disponibilidade de gabarito remove todas as justificativas da questão para nova revisão.

## Submissões integradas

Use `POST /api/v1/questions/` com autenticação. Quando `alternatives` está presente, envie todas as opções. Uma lista vazia ou incompleta é inválida. A API valida o gabarito e grava a questão, as alternativas e as evidências em uma transação. Em caso de falha, nenhum registro da submissão é salvo. O autor é o usuário autenticado. Mesmo uma questão enviada por administrador começa em `pending`.

Exemplo com `Content-Type: application/json`

```json
{
  "text": "Which protocol resolves domain names?",
  "track": "network",
  "level": "hcia",
  "question_type": "single_answer",
  "has_answer_key": true,
  "alternatives": [
    {
      "text": "DNS",
      "is_correct": true,
      "sources": [{"source": "https://www.rfc-editor.org/rfc/rfc1034"}]
    },
    {"text": "FTP"},
    {"text": "SSH"},
    {"text": "SNMP"}
  ]
}
```

A posição corresponde à ordem da lista. O padrão de `is_correct` é `false`. Em questões sem gabarito, use `has_answer_key: false` e não marque nenhuma opção. Para verdadeiro/falso, envie exatamente as duas opções no modo integrado. A resposta HTTP 201 traz os IDs das alternativas e omite as evidências privadas.

### Imagens na mesma requisição

Use `multipart/form-data`. O campo de texto `payload` contém o JSON da questão. Repita o campo `images` para cada arquivo. O número em `image` é o índice do arquivo na sequência, começando em zero. Cada arquivo precisa ser referenciado uma única vez. URL e imagem são entradas separadas de `sources`.

```bash
curl -X POST "$API_URL/api/v1/questions/" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -F 'payload={"text":"Is TCP connection-oriented?","track":"network","level":"hcia","question_type":"true_false","has_answer_key":true,"alternatives":[{"text":"True","is_correct":true,"sources":[{"image":0},{"source":"https://www.rfc-editor.org/rfc/rfc9293"}]},{"text":"False"}]}' \
  -F 'images=@reference.png'
```

### Acompanhamento pelo autor

- `GET /api/v1/questions/my-submissions/` lista as próprias submissões em todos os estados. A rota `my-pending/` continua disponível para listar apenas as pendentes.
- `GET /api/v1/questions/my-submissions/{id}/` retorna o detalhe. `PUT` e `PATCH` aceitam pendências, rejeições e pedidos de alteração do próprio autor. `DELETE` aceita somente pendências. Registros fora do escopo retornam HTTP 404.
- Após aplicar a migration `questions.0011_archive_submissions`, `DELETE` em `my-submissions/` ou `my-pending/` mantém o HTTP 204. Uma pendência com histórico passa para `archived` e preserva alternativas, evidências e revisões. Apenas pendências sem histórico são excluídas fisicamente.
- Para arquivar explicitamente uma pendência, rejeição ou pedido de alteração, use `POST /api/v1/questions/my-submissions/{id}/archive/` sem corpo. A submissão continua visível ao autor em `my-submissions/` e sai da fila de revisão. O arquivo é somente leitura e não admite reenvio.
- Para editar várias alternativas existentes, envie seus IDs e os campos alterados. A API preserva as posições e os vínculos com as fontes e valida o resultado completo antes de confirmar a alteração. IDs repetidos ou de outra questão invalidam toda a operação.
- Use as rotas de alternativas para adicionar ou remover itens e as [rotas de evidências](#evidências-privadas-e-justificativas) para enviar, substituir ou excluir fontes depois do cadastro.

Exemplo de `PATCH` para mudar o gabarito de resposta única entre duas opções existentes

```json
{
  "alternatives": [
    {"id": 101, "is_correct": false},
    {"id": 102, "is_correct": true}
  ]
}
```

## Revisão de questões

As rotas administrativas começam em `/api/v1/questions/review/` e exigem `is_staff`. A fila paginada mostra apenas pendências. O detalhe por ID continua disponível após a decisão e contém autor, alternativas, evidências privadas e histórico. As imagens são baixadas na rota autenticada de evidências.

| Método | Caminho relativo | Uso |
|---|---|---|
| GET | raiz da fila | Listar pendências |
| GET | `{id}/` | Abrir uma questão para revisão |
| GET | `imported-corrections/` | Listar importações sem autor rejeitadas ou com alterações solicitadas |
| PATCH | `{id}/` | Corrigir conteúdo pendente, aprovado ou da fila de importações para correção |
| POST | `{id}/resubmit/` | Devolver uma importação corrigida à fila de pendências sem alterar a autoria |
| POST | `{id}/approve/` | Aprovar após validar a estrutura, inclusive quando o administrador é o autor |
| POST | `{id}/reject/` | Rejeitar com motivo obrigatório em `feedback` |
| POST | `{id}/request-changes/` | Solicitar alterações, com orientações em `feedback` |
| POST | `{id}/mark-duplicate/` | Identificar duplicata indicando `duplicate_of` com o ID de uma questão aprovada |
| GET | `{id}/history/` | Consultar decisões, reenvios e edições administrativas em ordem cronológica |

Use `{}` para aprovar sem comentário, `{"feedback":"Please check the answer key."}` para informar o motivo da rejeição e `{"duplicate_of":42}` para apontar a original. As decisões só se aplicam a questões pendentes. A alteração direta de `status` na rota administrativa de edição retorna HTTP 400. Se outra decisão já tiver sido registrada, a API retorna HTTP 409.

Questões aprovadas sem gabarito ou sem justificativas completas podem aparecer na consulta. Para indicar ausência de gabarito, use `has_answer_key=false` e nenhuma opção marcada. A aprovação exige a quantidade correta de alternativas e um gabarito consistente quando declarado. Aprovar a questão não valida as evidências automaticamente.

### Edição administrativa

A administração pode corrigir uma questão aprovada mantendo a aprovação. Em `PATCH /api/v1/questions/review/{id}/`, combine mudanças de tipo, edição de itens existentes em `alternatives`, inclusões em `add_alternatives` e remoções em `remove_alternative_ids`. Exemplo para converter uma questão de quatro itens em verdadeiro ou falso, mantendo os IDs 101 e 102.

```json
{
  "question_type": "true_false",
  "alternatives": [
    {"id": 101, "text": "True", "is_correct": true},
    {"id": 102, "text": "False", "is_correct": false}
  ],
  "remove_alternative_ids": [103, 104]
}
```

Para adicionar itens, use por exemplo `"add_alternatives": [{"text": "C", "is_correct": false}, {"text": "D", "is_correct": false}]` junto com o novo tipo. A validação considera o conjunto final. Um erro desfaz a operação inteira. Os itens mantidos preservam as fontes. Remover uma alternativa exclui as evidências associadas a ela. A API recusa a remoção de uma alternativa usada em uma resposta anterior.

Alterações no tipo, enunciado ou disponibilidade de gabarito invalidam todas as justificativas. Mudar o texto ou a marcação de uma alternativa invalida a justificativa daquele item. Repetir valores idênticos não cria uma edição no histórico. Reenviar uma evidência idêntica preserva a autoria e a validação.

Para importações com chave de origem e sem autor, qualquer administrador pode corrigir uma rejeição ou pedido de alteração e chamar `POST /api/v1/questions/review/{id}/resubmit/`. A aprovação continua exigindo uma decisão explícita. O histórico registra quem corrigiu e reenviou a questão.

### Correção pelo autor

1. Confira as decisões e os comentários em `GET /api/v1/questions/my-submissions/{id}/history/`. Essa representação omite a identificação do revisor e os detalhes administrativos.
2. Para `rejected` ou `changes_requested`, corrija a submissão com `PATCH /api/v1/questions/my-submissions/{id}/`. As rotas de alternativas e evidências também permitem correções pelo autor nesses estados.
3. Envie `POST /api/v1/questions/my-submissions/{id}/resubmit/` sem corpo. A API valida a questão, volta a `pending` e preserva as decisões anteriores. Uma questão marcada como `duplicate` não pode ser reenviada.

A migration `questions.0008_question_review` incorpora decisões e feedbacks antigos como eventos `legacy`. Informações desconhecidas permanecem nulas. O histórico registra transições e campos editados, sem guardar cópias integrais de cada versão do conteúdo.

### Denúncias de questões

Aplique a migration `questions.0009_question_reports`. Todas as rotas abaixo exigem autenticação e usam o prefixo `/api/v1/questions/`.

| Método | Rota | Uso |
| --- | --- | --- |
| POST | `{id}/report/` | Denunciar uma questão aprovada com `{"description":"O enunciado está incompleto"}` |
| GET | `reports/` | Administração consulta a fila paginada, da denúncia mais antiga à mais recente |
| GET | `reports/{id}/` | Administração consulta uma denúncia pelo ID, inclusive após encerramento |
| POST | `reports/{id}/resolve/` | Administração encerra com `{"status":"resolved","resolution":"Enunciado corrigido"}` ou usa `dismissed` para uma denúncia improcedente |

A fila usa `status=pending` por padrão. Para consultar decisões, use `?status=resolved` ou `?status=dismissed`. Apenas contas com `is_staff` acessam a fila, os detalhes e a resolução.

Cada usuário pode manter uma denúncia pendente por questão. Repetir o envio enquanto ela estiver pendente ou tentar substituir uma decisão retorna HTTP 409. Após o encerramento, um novo envio cria outro registro. A justificativa da decisão é obrigatória. Para corrigir o conteúdo, use a rota de revisão separadamente. A denúncia e o encerramento preservam a publicação da questão.

### Importação de Computing HCIA

Use o comando específico para `computing_questions.json`. O arquivo original contém campos antigos e IDs de fontes repetidos. Carregá-lo diretamente com `loaddata` pode causar colisões.

Após aplicar as migrations, simule a importação a partir da raiz do repositório.

```bash
cd src
uv run --no-sync --env-file ../.env python manage.py import_computing --dry-run > /tmp/computing-preview.json
```

Confira o relatório JSON e o banco de destino. Para gravar, execute em `src/` sem a opção de simulação.

```bash
uv run --no-sync --env-file ../.env python manage.py import_computing > /tmp/computing-import.json
```

O comando grava questões, alternativas e URLs em uma transação. As questões válidas da carga inicial entram aprovadas para consulta, inclusive em produção. O histórico identifica a carga legada. As URLs ficam pendentes de revisão e a carga não habilita estudo ou simulado por si só. A data antiga `approved_at` segue a migração histórica para `created_at`. Nenhum autor, revisor ou texto explicativo é atribuído.

A migration `0010_question_import_key` cria uma chave única opcional para a origem. Reexecutar o comando ignora IDs já importados, inclusive após edições ou rejeições. Dados carregados antes por outros meios não têm essa chave e podem gerar duplicatas. Reverter a migration remove o vínculo com a fixture.

Na primeira carga em banco vazio, das 697 questões, 645 passam na validação estrutural (490 de resposta única, 4 múltiplas e 151 verdadeiro/falso), com 2.278 alternativas e 305 URLs.

- `rejected` lista os 52 IDs com problemas de formato. Corrija na origem e simule novamente.
- `missing_markings` registra cinco gabaritos declarados sem marcação. Os itens 50 e 183 entram sem gabarito. Os demais falham na validação de formato. `without_key` identifica itens originalmente declarados sem gabarito e sem marcações.
- `repeated_text` agrupa enunciados iguais para conferência, sem descartar automaticamente as questões.
- `invalid_sources` identifica 377 referências textuais sem URL, preservadas no arquivo original. Das 320 URLs, 15 pertencem a questões excluídas da carga. `repeated_source_ids` registra IDs repetidos, mantendo cada vínculo separado.

### Novos lotes JSON

Use uma lista de questões no formato da submissão integrada. Cada questão deve ter um `external_id` textual estável dentro do lote e todas as alternativas. As fontes opcionais são URLs.

```json
[
  {
    "external_id": "q001",
    "track": "network",
    "level": "hcia",
    "question_type": "true_false",
    "text": "O TCP é orientado à conexão.",
    "has_answer_key": true,
    "alternatives": [
      {"text": "True", "is_correct": true},
      {"text": "False", "is_correct": false}
    ]
  }
]
```

Em `src/`, simule primeiro e escolha uma das duas formas de gravação.

```bash
uv run --no-sync --env-file ../.env python manage.py import_questions lote.json --batch network-01 --dry-run
# Importar para revisão
uv run --no-sync --env-file ../.env python manage.py import_questions lote.json --batch network-01
# Ou aprovar na primeira importação
uv run --no-sync --env-file ../.env python manage.py import_questions lote.json --batch network-01 --approve-as admin@example.org
```

O comando é para operadores com acesso confiável ao servidor. O e-mail identifica um administrador ativo para o histórico e não autentica o operador. O JSON não controla a aprovação. As fontes continuam pendentes.

Use de 1 a 64 letras ASCII, números, hífens ou sublinhados no lote e no ID. O lote `computing` é reservado à fixture inicial. A chave interna `import_key` combina lote e ID. Repita o mesmo lote para acrescentar itens sem alterar os anteriores. Mudar o lote permite reutilizar IDs e pode duplicar conteúdo. Se algum item novo falhar na validação, nada é gravado. Para aprovar itens já importados como pendentes, use a revisão administrativa.

### Modo Consulta

Todas as rotas exigem autenticação. Use `GET /api/v1/questions/metadata/` para obter os valores aceitos em `tracks`, `levels` e `question_types`.

```http
GET /api/v1/questions/?track=cloud&track=computing&level=hcia&question_type=single_answer&search=linux&page=1&page_size=10
GET /api/v1/questions/42/
```

A listagem e o detalhe exibem somente questões aprovadas. Repita um filtro para selecionar vários valores. Filtros diferentes são combinados por interseção. A busca `search` encontra trechos no enunciado ou nas alternativas sem diferenciar maiúsculas de minúsculas. Cada questão aparece uma vez, em ordem crescente de ID. O filtro anterior `text` continua restrito ao enunciado. Use `has_answer_key=true` ou `false` para filtrar pela disponibilidade de gabarito.

O gabarito aparece imediatamente em `alternatives[].is_correct`. Quando `has_answer_key=false`, o campo agora retorna `null` em vez de um booleano. A consulta também deixa de retornar `reviewed_at`. O campo `explanation` contém somente o texto publicado ou uma string vazia. Autoria, evidências privadas e histórico administrativo ficam fora da resposta.

Enquanto houver uma tentativa de simulado sem `end_date` para a conta, a lista e o detalhe retornam HTTP 403. O encerramento libera a consulta se não houver outra tentativa aberta.

### Correção compartilhada de respostas

O estudo usa `AnswerKey.from_version(question.current_version)` para corrigir a resposta com a versão publicada. O serviço interno `apps.questions.grading` também está disponível para a futura integração dos simulados. `AnswerKey.from_question(question)` valida a elegibilidade e captura os IDs das alternativas e das respostas corretas em memória. O gabarito é interno e não deve ser serializado para o estudante antes da correção. Use `prefetch_related("alternatives")` ao preparar várias questões.

```python
from apps.questions.grading import AnswerKey

key = AnswerKey.from_question(question)
outcome = key.grade(selected_alternatives)
```

Passe uma lista de IDs inteiros positivos, distintos e pertencentes à questão. Resposta única e verdadeiro/falso exigem uma seleção. Em múltipla escolha, uma seleção parcial ou com itens extras é incorreta. A ordem não importa. Uma entrada inválida levanta `django.core.exceptions.ValidationError`.

No estudo, a seleção vazia é inválida. No encerramento de um simulado, use `key.grade(selected_alternatives, allow_blank=True)` para distinguir `unanswered` de `incorrect`. O método `outcome.points(weight)` recebe o peso em `Decimal` da configuração da prova. Só `correct` recebe o valor integral.

O serviço não grava tentativas nem altera as rotas de simulados legadas. O aplicativo study usa esse serviço para corrigir e registrar as tentativas individuais.

### Estudo livre

Use `GET /api/v1/study/questions/` para navegar e `GET /api/v1/study/questions/{id}/` para abrir uma questão. Ambas as rotas exigem autenticação e retornam HTTP 403 durante um simulado ativo. A lista e o detalhe mostram somente questões aprovadas e versionadas com gabarito consistente e justificativa publicada em cada alternativa correta. O detalhe de uma questão indisponível retorna HTTP 404.

A resposta traz `id`, `version`, `text`, `track`, `level`, `question_type` e `alternatives`. Cada alternativa traz apenas ID, posição e texto. Abrir a questão novamente oculta a solução, mesmo depois de uma tentativa anterior. Navegar não registra respostas.

```http
GET /api/v1/study/questions/?track=network&track=cloud&level=hcia&search=linux&ordering=random&seed=rodada-1&page_size=10
GET /api/v1/study/questions/?answer_status=incorrect&ordering=newest
```

- Repita `track`, `level` e `question_type` para selecionar vários valores. Use `search` para pesquisar no enunciado e nas alternativas. Siga `next` e `previous` para navegar pelas páginas.
- Use `ordering=oldest` (padrão) ou `newest` para ordenar pela data de criação, com desempate por ID. Em `ordering=random`, mantenha a mesma `seed` de até 64 caracteres para preservar a ordem entre páginas de um conjunto estável. Sem esse parâmetro, a ordem é reproduzível por usuário. Altere a semente para sortear outra ordem.
- Em estudo e consulta, `answer_status=answered` seleciona questões já respondidas e `unanswered` seleciona as nunca respondidas. `incorrect` considera apenas o último resultado de estudo do próprio usuário, por data e depois ID. Respostas de simulado não entram no filtro. Ao confirmar uma nova resposta, o conjunto filtrado pode mudar.

### Tentativas de estudo

Aplique todas as migrations com `python manage.py migrate`. O histórico começa vazio e não incorpora respostas de simulados antigos.

| Método | Rota | Resultado |
|---|---|---|
| POST | `/api/v1/study/questions/{id}/answer/` | Confirma a seleção da questão e devolve a tentativa corrigida com HTTP 201 |
| GET | `/api/v1/study/attempts/` | Histórico paginado da conta, em ordem decrescente de data e ID |
| GET | `/api/v1/study/attempts/{id}/` | Detalhe de uma tentativa própria pelo ID da tentativa |

**Mudança incompatível na fase 3.1.** Envie em JSON os IDs das alternativas e a `version` recebida na leitura. O campo é obrigatório e deve ser um inteiro positivo. A ausência ou o formato inválido retorna HTTP 400. Se ela estiver desatualizada, a API retorna HTTP 409 sem gravar tentativa. Recarregue a questão antes de confirmar novamente.

```json
{"version": 1, "selected_alternatives": [101, 103]}
```

Cada POST válido cria uma nova tentativa, inclusive quando a seleção se repete. Após confirmar, alterações visuais da seleção não devem gerar outro POST. O servidor determina a conta, a data e o resultado. A resposta contém `id`, `question`, `answered_at`, `selected_alternatives`, `is_correct` e `snapshot`. O campo `snapshot` apresenta o conteúdo da versão vigente na confirmação, incluindo classificação, enunciado, alternativas em ordem, gabarito e justificativas publicadas. Alterações posteriores no banco de questões não reescrevem o histórico.

As três rotas exigem autenticação e retornam HTTP 403 enquanto a conta tiver simulado em andamento. Uma tentativa de outra pessoa ou questão indisponível para estudo retorna HTTP 404. Seleções inválidas retornam HTTP 400 sem criar tentativa.

### Versionamento das questões

A primeira aprovação cria uma `QuestionVersion`. Alterações no enunciado, track, nível, tipo, alternativas, gabarito ou justificativa publicada geram uma nova versão na mesma transação da edição. A carga inicial também cria versões. Rascunhos, evidências privadas, denúncias, respostas e edições sem mudança de conteúdo não geram versões.

As tentativas compartilham o conteúdo da versão por referência. A seleção, o resultado e a data permanecem individuais. O histórico continua retornando `snapshot` com a mesma estrutura. O PostgreSQL bloqueia alterações e exclusões das versões. Use os fluxos administrativos para editar questões, pois alterações diretas no banco não publicam versões. A consulta de questões versionadas, o estudo e a correção usam o conteúdo de `Question.current_version`. A consulta continua aceitando registros legados aprovados sem versão. O estudo exige uma versão vigente elegível. Alterações diretas nos dados de edição não substituem o conteúdo publicado.

**Atualização de banco existente.** Faça backup, suspenda as gravações e aplique todas as migrations antes de iniciar o código novo. A migration `questions.0012` cria a tabela de versões. As migrations `study.0002` a `study.0004` vinculam as tentativas, agrupando cópias consecutivas iguais por questão em ordem de data e ID. A primeira observação de uma versão histórica fornece a data usada na migração. Edições antigas sem registro nas tentativas não podem ser reconstruídas. Questões aprovadas recebem uma versão do conteúdo atual quando necessário.

As migrations `questions.0013` a `questions.0015` dependem de `study.0004`. Elas vinculam as questões aprovadas à última versão existente e calculam a elegibilidade a partir do conteúdo histórico. No PostgreSQL, o preenchimento ocorre em transação com bloqueio da tabela de versões e suspensão temporária do gatilho de imutabilidade. Execute as migrations com o proprietário da tabela. O banco rejeita vínculos entre uma questão e a versão de outra.

A publicação calcula `QuestionVersion.is_eligible_for_study` para cada versão nova. A elegibilidade exige formato e gabarito válidos e justificativa publicada para cada item correto. A importação em lote grava questões, alternativas, evidências e, quando aprovadas, versões e eventos de aprovação na mesma transação. Aprovar o lote sem justificativas libera somente a consulta.

A reversão até `study.0001` restaura as cópias individuais. Reverter também `questions.0012` remove a tabela de versões, inclusive versões sem tentativas. As rotas legadas de simulados continuam inalteradas.

## Integração contínua do backend

O workflow [Backend CI](.github/workflows/ci.yml) roda em pull requests destinados a
`develop` e `main` e em pushes nessas branches. Um novo envio ao mesmo PR cancela
a execução anterior. Os três jobs rodam em paralelo.

- **Code Quality** verifica lint e formatação com Ruff. As migrations ficam fora do Ruff.
- **Django Checks** verifica a configuração, alterações de modelos sem migration
  e a geração do OpenAPI. Avisos do gerador de schema também falham o job.
- **Tests** executa a suíte, mostra a cobertura no resumo e guarda `coverage.xml`
  por sete dias. A cobertura inclui ramificações e ainda não tem limite mínimo.

Os dois jobs Django usam instâncias independentes de PostgreSQL 17, e-mail em
memória e configurações descartáveis. O workflow não requer secrets de produção
e não realiza deploy.

### Verificação local

Na raiz, use o Python indicado em `.python-version` e instale as dependências com uv.

```bash
uv sync --locked
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
```

Para verificar os arquivos antes de cada commit, instale o hook opcional.
Ele apenas verifica os arquivos. Para formatar, use `uv run --no-sync ruff format .`.

```bash
uv run --no-sync pre-commit install
uv run --no-sync pre-commit run --all-files
```

Para reproduzir os checks Django, configure o `.env` na raiz com um PostgreSQL
de desenvolvimento cujo usuário possa criar o banco de testes. Execute em `src`
para garantir a descoberta da suíte e use o arquivo de configuração da raiz.

```bash
cd src
uv run --no-sync --env-file ../.env python manage.py check
uv run --no-sync --env-file ../.env python manage.py makemigrations --check --dry-run
uv run --no-sync --env-file ../.env python manage.py spectacular --validate --fail-on-warn --file /dev/null
export COVERAGE_RCFILE=../pyproject.toml
uv run --no-sync --env-file ../.env coverage run manage.py test --noinput
uv run --no-sync coverage report
uv run --no-sync coverage xml -o ../coverage.xml
cd ..
```

### Proteção das branches

Após a primeira execução no GitHub, configure uma regra de proteção para
`develop` e `main` em Settings → Rules → Rulesets. Para exigir as verificações
antes do merge, habilite a exigência de pull request e de status checks e
selecione `Code Quality`, `Django Checks` e `Tests` do GitHub Actions.

## Configurações de simulados

Após aplicar as migrations, consulte `GET /api/v1/exams/configurations/` com
autenticação. A resposta é uma lista das versões ativas para Cloud, Computing
e Network nos níveis HCIA e HCIP. Cada configuração inclui `track`, `level`,
`version`, `duration_minutes`, `passing_score` e `rules`. Cada regra informa
`question_type`, `quantity` e `points`, na ordem de apresentação dos blocos.
As pontuações são strings decimais.

| Nível | Minutos | Single Answer | Multiple Answer | True/False |
|---|---:|---:|---:|---:|
| HCIA | 60 | 25 × 16 | 20 × 18 | 15 × 16 |
| HCIP | 120 | 63 × 6,4 | 50 × 7,2 | 37 × 6,4 |

Os dois níveis têm 1.000 pontos e aprovação a partir de 600. A distribuição
do HCIP é provisória.

### Disponibilidade do banco

Use `GET /api/v1/exams/availability/?track=cloud&level=hcia` com autenticação.
O campo `can_start` indica se há questões suficientes nos três blocos. Cada
entrada de `blocks` informa `question_type`, `required` (quantidade exigida),
`available` (total elegível) e `missing` (quantidade faltante). A consulta
não reserva questões e não considera tentativas em andamento. A geração
confere a disponibilidade novamente antes de salvar a prova.

### Execução de simulados

Aplique as migrations antes de iniciar. As rotas abaixo exigem autenticação.
Envie os corpos de requisição como JSON.

| Método e rota | Uso |
|---|---|
| `POST /api/v1/exams/` | Iniciar com `{"track":"cloud","level":"hcia"}`. Retorna 201, identificador, track, nível, início e prazo absoluto. |
| `GET /api/v1/exams/current/` | Retomar a tentativa vigente. Retorna 404 se não houver prova em andamento. |
| `GET /api/v1/exams/{exam_id}/questions/` | Obter os itens ordenados, as alternativas embaralhadas e o progresso salvo. |
| `PUT /api/v1/exams/{exam_id}/questions/{item_id}/answer/` | Substituir a resposta com `{"selected_alternatives":[12]}`. Uma lista vazia limpa a resposta. |
| `PATCH /api/v1/exams/{exam_id}/questions/{item_id}/flag/` | Marcar uma dúvida com `{"flagged":true}` ou desmarcar com `false`. |

Use o `id` do item da prova como `item_id` e os IDs de suas alternativas
na resposta. Salvar uma resposta preserva a marcação e vice-versa. As duas
operações retornam o item atualizado sem resultado parcial. O servidor rejeita
seleções inválidas com 400 e retorna 404 para itens de outra prova ou usuário.

O início retorna 422 com as quantidades por bloco se faltar alguma questão e
409 se já existir uma tentativa aberta. A rota legada de início compartilha o
mesmo bloqueio. Tentativas legadas abertas devem ser encerradas pela rota legada.

Durante a prova, ficam bloqueados consulta, estudo, histórico detalhado de estudo,
submissões próprias, evidências, alternativas e revisão administrativa que
possam revelar soluções. No prazo ou depois dele, o servidor recusa alterações
com 409 enquanto a tentativa ainda estiver aberta e libera o acesso às soluções.

### Encerramento e revisão

As rotas abaixo são relativas a `/api/v1/exams/` e exigem autenticação.
Somente o dono da tentativa tem acesso.

| Método e rota | Comportamento |
|---|---|
| `POST {exam_id}/finish/` | Finaliza e corrige o que foi salvo. Envie sem corpo. |
| `POST {exam_id}/abandon/` | Abandona antes do prazo, sem nota nem revisão. Envie sem corpo. |
| `GET /api/v1/exams/` | Histórico paginado de provas geradas encerradas, da mais recente para a mais antiga. |
| `GET {exam_id}/results/` | Nota, aprovação, início, fim, duração, totais e desempenho por tipo. |
| `GET {exam_id}/review/` | Revisão completa ordenada com respostas, gabaritos e explicações publicadas. |
| `GET {exam_id}/review/{item_id}/` | Revisão de um item da prova. |

A resposta de encerramento inclui `closure` com `finished`, `abandoned` ou
`expired`. Repetir uma ação de encerramento devolve o estado já registrado.
A partir do prazo, até um pedido de abandono resulta em expiração. Nesse caso,
o tempo utilizado termina no prazo original. O histórico de abandonos retorna
`score` e `passed` nulos. A revisão de qualquer prova fica bloqueada durante
um simulado ativo. As evidências administrativas não fazem parte da revisão.

Em `results/`, o objeto `result` inclui `score`, `possible`, `passed`, `total`,
`correct`, `unanswered` e `blocks`. Os pontos são strings decimais. O servidor
usa a versão de cada questão, os pesos e a nota mínima salvos no início.
A múltipla escolha exige o conjunto correto completo. O endpoint legado de
encerramento também passou a rejeitar dados no corpo e preserva a nota existente.

### Expiração automática

O Compose inicia um worker e uma instância do Celery Beat. Em execução local,
configure o broker no arquivo de ambiente e execute em terminais separados
a partir de `src/`, com as migrations aplicadas.

```bash
uv run --env-file ../.env python -m celery -A core.celery worker --loglevel=info
uv run --env-file ../.env python -m celery -A core.celery beat --loglevel=info --schedule=/tmp/ict-celerybeat
```

Mantenha apenas um agendador por ambiente. A cada 30 segundos, a tarefa busca
até 100 tentativas vencidas. O prazo vale mesmo com o worker indisponível.
O histórico, a consulta do resultado ou da revisão, o encerramento explícito
e o início de outra prova também processam expirações pendentes do usuário.
