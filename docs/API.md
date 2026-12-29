# API e webhook

Para levar contratos, prazos e licitações ao Power BI, ao Excel ou ao sistema da empresa. Quem administra a conta cria a chave em **Conta → Integração**.

## Acesso

Mande a chave no cabeçalho. Ela aparece uma vez só; se perder, apague e crie outra.

```bash
curl -H "Authorization: Bearer papero_..." https://SEU-ENDERECO/api/v1/empresas
```

A chave alcança todas as empresas da conta. Limite: 600 pedidos a cada 10 minutos por chave.

A resposta é `{"itens": [...], "total": n}`. Com `?formato=csv` vem uma planilha em UTF-8, separada por vírgula, com os mesmos campos. Datas em `AAAA-MM-DD`, valores em reais com ponto decimal.

## Consultas

| Endereço | O que traz |
|---|---|
| `GET /api/v1/empresas` | `id`, `cnpj`, `nome` |
| `GET /api/v1/empresas/{id}/contratos` | Contratos com a vigência já somada aos aditivos |
| `GET /api/v1/empresas/{id}/licitacoes` | Licitações em análise, prazo, decisão e responsável |
| `GET /api/v1/empresas/{id}/abertas` | Licitações abertas na busca da empresa, sem as descartadas |
| `GET /api/v1/empresas/{id}/prazos` | O que aparece em Hoje, com quem cuida de cada prazo |
| `GET /api/v1/empresas/{id}/documentos` | Documentos e validades |
| `GET /api/v1/empresas/{id}/notas` | Notas a receber, com situação e dias de atraso |
| `GET /api/v1/licitacoes/{id}` | A análise inteira, com página e trecho de cada exigência |

Campos que pedem atenção:

- **`contratos.aditivos_conferidos`** falso quer dizer que o PNCP ainda não respondeu sobre os aditivos: a data de `fim` pode estar errada.
- **`contratos.a_conferir`** traz o motivo quando a data é duvidosa. Não trate essa data como certa.
- **`licitacoes.prazo`** é o fim das propostas ou a sessão, conforme `o_que_e_o_prazo`.
- **`abertas.onde`** diz se a palavra estava no `objeto` ou num `item`.

## Mandar licitações para análise

Precisa de uma chave criada com essa permissão. Até 60 endereços por vez; repetida não gasta análise do plano.

```bash
curl -X POST https://SEU-ENDERECO/api/v1/licitacoes \
  -H "Authorization: Bearer papero_..." -H "Content-Type: application/json" \
  -d '{"empresa": "ID", "enderecos": ["https://pncp.gov.br/app/editais/00394460000141/2026/1"]}'
```

Resposta: `{"novas": 1, "repetidas": 0, "sem_saldo": false, "total": 1}`.

## Mandar notas a receber

Também precisa de chave com permissão de escrita. `contrato` é o `id` devolvido em `/contratos`; `valor` é o líquido, já sem retenções. Sem `vencimento`, conta o prazo do contrato, ou 30 dias. A nota com o mesmo número no mesmo contrato não é gravada de novo.

```bash
curl -X POST https://SEU-ENDERECO/api/v1/empresas/ID/notas \
  -H "Authorization: Bearer papero_..." -H "Content-Type: application/json" \
  -d '{"notas": [{"contrato": "ID", "numero": "1187", "emissao": "2026-10-01", "vencimento": "2026-10-31", "valor": 48310.72}]}'
```

Resposta: `{"novas": 1, "repetidas": 0}`. Se a chamada trouxer uma nota só e ela já existir, a resposta é 409.

## Erros

| Código | Motivo |
|---|---|
| 401 | Chave ausente, errada ou apagada |
| 402 | O plano da conta não inclui integração |
| 403 | A chave é só leitura |
| 404 | Empresa ou licitação não existe nessa conta |
| 409 | A nota enviada já está cadastrada |
| 429 | Muitos pedidos; espere alguns minutos |

## Webhook

A cada aviso, um `POST` em JSON para o endereço cadastrado. Precisa ser `https`, na porta padrão e na internet pública.

```json
{"id": 812, "tipo": "licitacao.mudou", "quando": "2026-12-28T15:04:05Z", "nivel": "urgente",
 "titulo": "Mudou: Serviço de limpeza predial", "texto": "Data da sessão: 10/01/2027 → 17/01/2027.",
 "empresa": "ID", "endereco": "https://SEU-ENDERECO/a/abc"}
```

| `tipo` | Quando |
|---|---|
| `licitacoes.novas` | Abriram licitações na busca da empresa |
| `licitacao.mudou` | O órgão mudou data, situação ou arquivo de uma licitação acompanhada |
| `contrato.aditivo` | Saiu aditivo ou apostila num contrato |
| `prazo` | Contrato, certidão, garantia, reajuste ou sessão chegando perto |
| `teste` | Ao ligar o webhook |

Qualquer resposta 2xx em até 10 segundos vale como entregue. Se falhar, tentamos de novo a cada 10 minutos, na mesma ordem, e desligamos depois de três dias, com aviso na conta. O mesmo aviso pode chegar duas vezes: use o `id` para não repetir.

**Confira a assinatura.** O cabeçalho `X-Papero-Assinatura` traz `t=HORA,v1=ASSINATURA`, um HMAC-SHA256 de `HORA.CORPO` com o segredo mostrado ao ligar.

```python
import hashlib, hmac, time

def confere(segredo: str, cabecalho: str, corpo: bytes) -> bool:
    p = dict(x.split("=", 1) for x in cabecalho.split(","))
    certa = hmac.new(segredo.encode(), p["t"].encode() + b"." + corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(certa, p["v1"]) and abs(time.time() - int(p["t"])) < 300
```
