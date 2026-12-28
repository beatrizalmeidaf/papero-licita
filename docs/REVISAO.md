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
