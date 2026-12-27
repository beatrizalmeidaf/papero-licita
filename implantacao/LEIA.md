# Colocar na internet

Precisa de um servidor Linux com Docker (4 núcleos e 12 GB de memória para duas análises ao mesmo tempo), um domínio apontado para ele e uma conta de envio de e-mail (SMTP).

```bash
cd implantacao
cp exemplo.env .env      # preencha
docker compose up -d --build
```

O Caddy cuida do certificado HTTPS. Sem segredo, SMTP, contato ou responsável, o servidor não abre e diz o que falta.

## Cobrança (Stripe)

1. Crie um **Payment Link** de assinatura mensal para cada plano, com o mesmo preço do `.env`.
2. Em cada link, ponha o metadado `plano` com o valor `individual` ou `escritorio`. Sem ele o pagamento não libera o plano.
3. Crie um webhook para `https://SEU_DOMINIO/api/pagamento` com os eventos `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `customer.subscription.updated` e `customer.subscription.deleted`. O segredo `whsec_…` vai em `PAPERO_STRIPE_WEBHOOK`.
4. Ative o portal do cliente e ponha o link em `PAPERO_STRIPE_PORTAL`: é onde a pessoa cancela.
5. Faça uma compra em modo de teste antes de abrir.

Quem pagar por fora (Pix, boleto): `docker compose exec app papero-licita plano EMAIL individual`.

## Cópia de segurança

Tudo fica no volume `dados`. O banco: `docker compose exec app python -c "import sqlite3; sqlite3.connect('/dados/papero.db').backup(sqlite3.connect('/dados/copia.db'))"`, e leve a cópia para fora do servidor.

## Limites

- Um processo só. Não suba duas cópias do app sobre os mesmos dados.
- Página digitalizada não passa por OCR no site; aparece em "Ler no original".
- Os textos de privacidade e termos descrevem o que o programa faz. Peça revisão jurídica antes de cobrar.
