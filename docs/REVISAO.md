# Revisão por especialista

Os números de acerto foram medidos contra uma lista feita por IA. Enquanto alguém da área não conferir essa lista, eles são provisórios. **Isso não dá para automatizar:** precisa de uma pessoa que trabalhe com habilitação.

## Quem chamar

Pregoeiro, agente de contratação, advogado de licitações ou analista que monta habilitação toda semana. Não vale quem ajudou a fazer o programa. O ideal são duas pessoas, sem conversar entre si, nos mesmos editais.

## Como fazer

1. Mande o endereço <https://beatrizalmeidaf.github.io/papero-licita/revisao/>. Funciona no navegador, sem cadastro, e nada é enviado.
2. A pessoa marca, em cada trecho, os documentos que ele exige, e julga os alertas de valores que não batem. São 16 editais, com 960 trechos, e 29 alertas. Dá para parar no meio: cada edital terminado já conta, e a ordem é sorteada.
3. No fim, ela baixa o arquivo de respostas e manda para você.
4. Rode:

```bash
python benchmark/preparar.py PASTA_DOS_EDITAIS CACHE        # uma vez; ver RESULTADOS.md
cd benchmark && python revisao.py calcular ../CACHE respostas.json
```

A página não mostra a resposta da IA nem a do programa, para não influenciar. Peça que a pessoa não consulte o repositório antes de terminar.

## O que sai

- quanto a lista da IA concorda com o especialista;
- **o acerto do programa medido pela resposta do especialista**, com intervalo de 95%: é esse o número para publicar;
- cada diferença, para conferir uma a uma;
- com dois arquivos, quanto os especialistas concordam entre si. Se discordarem muito, a própria tarefa é ambígua, e isso deve ser dito.

Publique o número que sair, mesmo que seja pior. Diga quantas pessoas revisaram, a experiência delas e quantos editais.

Se alguma regra mudar por causa da revisão, estes 16 editais deixam de ser teste cego: colete um mês novo para medir de novo.

## Revisão dos alertas em concorrência

É outra página, mais curta: <https://beatrizalmeidaf.github.io/papero-licita/revisao/alertas/>. São os 52 alertas de concorrência eletrônica de novembro e dezembro de 2025 e janeiro de 2026, com o recorte da página original. A pessoa responde se os documentos dizem mesmo valores diferentes e, quando sim, se isso importa para quem participa. A ordem é sorteada, e a página não mostra o mês nem o julgamento da IA.

No fim, ela baixa `respostas-alertas-nov-jan.json` e manda para você. Então:

```bash
cd benchmark && python revisao_alertas.py calcular ALERTAS.json respostas-alertas-nov-jan.json
```

Sai quantos alertas procedem pela resposta do especialista, com e sem o filtro Qwen3-14B, com intervalo de 95%; a concordância com a IA; e cada diferença. Aceita dois arquivos, para comparar dois especialistas. `ALERTAS.json` traz os trechos e o número de cada alerta em `julgamento_alertas_concorrencia.json`; não está no repositório.

Quem revisar não deve ver antes o `RESULTADOS.md` nem os arquivos de julgamento.
