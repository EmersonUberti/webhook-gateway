# Webhook Gateway

Gateway em **Python + FastAPI** que recebe webhooks de sistemas externos (chatbot, pagamentos, IoT), valida a autenticidade de cada chamada e transforma eventos em ações. Exemplo incluído: quando uma **linha de produção para**, o evento abre automaticamente um **chamado** com prioridade.

[![CI](https://github.com/EmersonUberti/webhook-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/EmersonUberti/webhook-gateway/actions/workflows/ci.yml)

## Fluxo

```mermaid
sequenceDiagram
    participant O as Origem (chatbot)
    participant G as Gateway
    participant DB as Banco
    participant H as Handler
    O->>G: POST /webhooks/chatbot (X-Timestamp, X-Signature)
    G->>G: limite de tamanho, HMAC e janela de tempo
    G->>DB: grava evento (único por origem + id)
    G-->>O: 202 Accepted (ou 200 duplicate)
    G->>H: processa em segundo plano
    H->>DB: abre chamado / marca PROCESSED, IGNORED ou FAILED
```

## Segurança

| Ataque | Defesa |
| --- | --- |
| Chamada forjada | Assinatura **HMAC-SHA256** do corpo, comparada em tempo constante |
| Replay (reenviar uma chamada capturada) | Timestamp assinado junto com o corpo e janela de 5 minutos |
| Reentrega duplicada | Restrição única `(origem, id do evento)`; repetição responde `200 duplicate` sem reprocessar |
| Payload gigante (DoS) | Limite de tamanho lido em blocos, mesmo quando o `Content-Length` mente |
| Descoberta de origens | Origem inexistente responde igual a assinatura inválida |
| Troca de segredo | Vários segredos por origem: o antigo continua valendo durante a rotação |
| Vazamento em logs | Erros de handler guardam só o tipo da exceção, nunca o payload |

## Confiabilidade

- Resposta **202** imediata e processamento em segundo plano, para a origem não estourar timeout
- Falha em um handler desfaz só o que ele gravou e marca o evento como `FAILED`
- Reprocessamento manual via `/admin/events/{id}/reprocess`
- Eventos pendentes são **retomados automaticamente** quando o serviço reinicia

## Endpoints

| Método | Rota | Descrição |
| --- | --- | --- |
| POST | `/webhooks/{origem}` | Recebe um webhook assinado |
| GET | `/admin/events` | Lista eventos (filtro por `status`) |
| POST | `/admin/events/{id}/reprocess` | Reprocessa um evento com falha |
| GET | `/admin/tickets` | Lista chamados abertos |
| GET | `/health` | Health check |

Rotas `/admin` exigem o header `X-Admin-Token`.

## Como assinar uma chamada (lado da origem)

```python
import hashlib, hmac, json, time
import httpx

secret = "segredo-compartilhado"
body = json.dumps(
    {
        "id": "evt-001",
        "type": "linha_producao.parada",
        "data": {"linha": "L-07", "motivo": "Esteira travada", "critica": True},
    }
).encode()
ts = str(int(time.time()))
sig = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()

httpx.post(
    "http://localhost:8000/webhooks/chatbot",
    content=body,
    headers={"Content-Type": "application/json", "X-Timestamp": ts, "X-Signature": sig},
)
```

## Como rodar

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:create_app --factory --reload
```

Com Docker:

```bash
docker build -t webhook-gateway .
docker run -p 8000:8000 --env-file .env webhook-gateway
```

## Adicionando um novo tipo de evento

Handlers são funções simples registradas por tipo em `app/processing.py`:

```python
def notify_payment(event: WebhookEvent, db: Session) -> None: ...


DEFAULT_HANDLERS["pagamento.aprovado"] = notify_payment
```

## Qualidade

```bash
pytest                 # 24 testes, cobertura de 99%
ruff check . && ruff format --check .
bandit -q -r app
pip-audit
```
