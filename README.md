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

A confirmação registra `email_verified_at` e mantém a conta inativa até aprovação administrativa. A fila de aprovação pertence à etapa 03. Contas já ativas mantêm o acesso e a migração preserva datas de confirmação desconhecidas como nulas.

| Configuração | Padrão | Uso |
|---|---:|---|
| `EMAIL_VERIFICATION_TTL_SECONDS` | 86400 | Validade do código |
| `EMAIL_VERIFICATION_COOLDOWN_SECONDS` | 60 | Intervalo entre envios para a mesma conta |

Para desenvolvimento local, use `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` e consulte a saída do worker. Trate o código como segredo. Em produção, configure SMTP e remetente. Se o broker estiver indisponível, o cadastro é preservado e a falha fica no log da API. Solicite reenvio após a recuperação. O worker faz até três novas tentativas em caso de falha de transporte do e-mail.
