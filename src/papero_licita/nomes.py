"""Nome de órgão como se escreve: o PNCP publica quase tudo em maiúsculas e sem acento.

A mesma lista de palavras está em telas/app.js, para o que é montado no navegador; um teste confere as duas."""

import re

ACENTOS = """administração agência água álcool alimentação amapá ambulatório américa araguaína assistência assembleia associação básica belém brasília câmara
ceará ciência ciências clínica clínicas comércio companhia comunicação concessões conservação consórcio contábil crédito cuiabá defesa desenvolvimento econômico econômica economia
educação elétrica eletrônica energética espírito estância estatística execução extensão farmácia fazendária finanças física florianópolis força fundação gestão goiás goiânia gráfica
habitação histórico imóveis indígena indústria informação informática inspeção instância instituição irrigação jaú joão josé judiciária judiciário jurídica justiça logística
macapá maceió maranhão médica medicina militar ministério modernização município municípios niterói núcleo obstetrícia oceanografia odontológica operações orçamento órgão
paraíba paraná patrimônio pecuária penitenciária piauí planejamento polícia política políticas população pública públicas público públicos previdência promoção proteção psicologia
química região regiões regulação relações república residência ribeirão rodoviária rondônia saúde são seção segurança servidores serviço serviços solidária superintendência técnica
técnico tecnológica tecnológico território transição trânsito tributária tribunal união universitária universitário urbanização vigilância vitória índio ícone áreas área acadêmica agrária agropecuária
contratação prestação aquisição manutenção mão necessários necessárias locação instalação instalações reposição substituição contínuo contínuos contínua condicionamento dedetização desratização desinsetização higienização climatização mecânica mecânico hidráulica hidráulicos elétricos elétrico técnicos preços preço período mínimo máximo óleo veículos veículo máquinas máquina móveis imóvel edifício edifícios prédio prédios dependências escritório licitação pregão eletrônico vigência
""".split()
_SEM = str.maketrans("áàâãéêíóôõúüç", "aaaaeeiooouuc")
_CERTA = {p.translate(_SEM): p for p in ACENTOS if p.translate(_SEM) != p}
_LIGA = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o", "com", "ao", "no", "na"}
_UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
_ESTADOS = "acre|alagoas|amazonas|amapa|bahia|ceara|distrito federal|espirito santo|goias|maranhao|minas gerais|mato grosso|para\\b(?=$|[ ,.-]*$)|do para\\b|paraiba|pernambuco|piaui|parana|rio de janeiro|rio grande|rondonia|roraima|santa catarina|sergipe|sao paulo|tocantins"
# nomes que se repetem de um estado para outro: sem a sigla, não dá para saber de qual se fala
_REPETE = re.compile(r"^(?:secretaria de estado|secretaria da|justica federal|policia (?:civil|militar)|tribunal de|tribunal regional|defensoria|ministerio publico d|procuradoria|assembleia legislativa|corpo de bombeiros|departamento (?:estadual|de))")


def proprio(s: str) -> str:
    """ "SECRETARIA DE ESTADO DA SAUDE - SES" vira "Secretaria de Estado da Saúde - SES". O que já tem minúscula fica igual."""
    if not s or s != s.upper():
        return s

    def troca(m: re.Match) -> str:
        p, antes = m[0].lower(), s[: m.start()]
        sigla = re.search(r"[-/(–] ?$", antes) and len(p) <= 6 and re.fullmatch(r" ?\)?", s[m.end() :])
        if sigla or p.isalpha() and 1 < len(p) <= 5 and p not in _LIGA and not re.search(r"[aeiouáéíóúâêôãõy]", p):
            return p.upper()
        if p == "para" and re.search(r"\bDO $", antes):
            return "Pará"
        return p if antes and p in _LIGA else _CERTA.get(p, p).capitalize()

    return re.sub(r"[^\W\d_]+", troca, s)


# o PNCP às vezes põe o estado na frente: "PARA MINISTERIO PUBLICO", "SAO PAULO SECRETARIA DA SAUDE"
ESTADOS = """acre AC|alagoas AL|amazonas AM|amapa AP|bahia BA|ceara CE|distrito federal DF|espirito santo ES|goias GO|maranhao MA|minas gerais MG|mato grosso do sul MS|mato grosso MT|para PA|paraiba PB|pernambuco PE|piaui PI|parana PR|rio de janeiro RJ|rio grande do norte RN|rio grande do sul RS|rondonia RO|roraima RR|santa catarina SC|sergipe SE|sao paulo SP|tocantins TO"""
_NA_FRENTE = {n: u for n, _, u in (x.rpartition(" ") for x in ESTADOS.split("|"))}
_ESTADO_ANTES = re.compile("^(" + "|".join(_NA_FRENTE) + ") (?=(?:ministerio publico|secretaria|tribunal|assembleia|defensoria|procuradoria|policia|corpo de bombeiros|departamento|controladoria)\\b)")


def orgao(s: str, uf: str | None = None) -> str:
    """O nome por extenso e, quando há um igual em cada estado, a sigla do estado."""
    s = " ".join((s or "").split())
    if s == s.upper() and (m := _ESTADO_ANTES.search(s.lower().translate(_SEM))):
        return f"{proprio(s[m.end() :])} ({_NA_FRENTE[m[1]]})"
    nome = proprio(s)
    t = nome.lower().translate(_SEM)
    if uf in _UFS and _REPETE.search(t) and not re.search(_ESTADOS, t) and "municip" not in t and not re.search(rf"\b{uf}\b", nome):
        return f"{nome} ({uf})"
    return nome
