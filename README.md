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
