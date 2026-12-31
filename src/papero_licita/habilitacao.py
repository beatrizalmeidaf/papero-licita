"""Exigências de habilitação (Lei 14.133/2021, arts. 62 a 70) e destino de cada cláusula.

Três respostas: "exigido", "revisar" e "nao_encontrado". Nunca "apto": o que decide é a pessoa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .modelo import Clausula, Documento, citacao_valida, dobrar

# tipo: (grupo, nome, padrão sobre o texto sem acento)
TIPOS: dict[str, tuple[str, str, str]] = {
    "ato_constitutivo": ("juridica", "Ato constitutivo / contrato social / registro comercial",
        r"ato constitutivo|decreto de autorizacao|autorizacao de funcionamento no brasil|contrato social|estatuto social|estatuto ou|registro comercial|requerimento de empresario|empresario individual|ccmei|inscricao no registro publico de empresas|certidao simplificada|ata d[ae] (respectiva )?fundacao|prova de (administracao|diretoria)|eleicao (de seus|dos) administradores|ato de (autorizacao|registro)[^.;]{0,30}para funcionamento|inscricao do ato\b"),
    "procuracao": ("juridica", "Procuração / representação", r"\bprocurac(ao|oes)\b|instrumento de mandato|carta de credenciamento"),
    "identidade": ("juridica", "Documento de identidade dos sócios/representantes", r"cedula de identidade|(documento|carteira) de identidade|\brg\b|documento (oficial )?de identificacao"),
    "cooperativa": ("juridica", "Documentos de cooperativa", r"cooperad[oa]s?|5\.?764|\bdrsci\b|quotas-partes|(documenta|regularidade)[^.;]{0,60}cooperativa"),
    "cnpj": ("fiscal", "Inscrição no CNPJ/CPF",
        r"(inscricao|registro|prova|comprova\w*|cartao)[^.;]{0,60}(cnpj|cadastro nacional d[ea]s? pessoas? juridicas?|\bcpf\b|cadastro de pessoas fisicas)|cartao (do )?cnpj|^\W*(?:[a-z]{1,3}|[\d.]+)?\W*cadastro nacional d[ea]s? pessoas? juridicas?"),
    "inscricao_contribuinte": ("fiscal", "Inscrição estadual/municipal",
        r"cadastro d?e? ?(de )?contribuintes?|inscricao (estadual|municipal)|contribuintes? (estadual|municipal|distrital)"),
    "fazenda_federal": ("fiscal", "Regularidade com a Fazenda Federal / INSS",
        r"fazenda (publica )?(nacional|federal)|(tributos|debitos|creditos)[^.;]{0,60}federa|divida ativa da uniao|receita federal|seguridade social|(debitos?|certidao|regularidade|quitacao)[^.;]{0,60}(\binss\b|previdenci)|fazendas? (publicas? )?[^.;]{0,30}federal"),
    "fazenda_estadual": ("fiscal", "Regularidade com a Fazenda Estadual/Distrital",
        r"(fazendas?|tributos|debitos|regularidade|certidao)[^.;]{0,80}(estadua(l|is)|distrital|do estado(?! onde))|certidao[^;]{0,140}secretaria d[ae] estado d[ae] (economia|fazenda|financas)|(certidao|prova|regularidade)[^;]{0,160}(\bicms\b|circulacao de mercadorias)"),
    "fazenda_municipal": ("fiscal", "Regularidade com a Fazenda Municipal",
        r"(fazendas?|tributos|debitos|regularidade|certidao)[^.;]{0,90}(municipa(l|is)|do municipio)|(certidao|prova|regularidade)[^.;]{0,60}(junto a|perante) o municipio|(certidao|prova|regularidade)[^.;]{0,60}\bao municipio d[aeo]"),
    "fgts": ("fiscal", "Regularidade do FGTS (CRF)", r"\bfgts\b|fundo de garantia (do|por) tempo"),
    "cndt": ("fiscal", "Débitos trabalhistas (CNDT)",
        r"\bcndt\b|debitos? (de natureza )?trabalhistas?|justica do trabalho|regularidade trabalhista"),
    "falencia": ("economica", "Certidão negativa de falência/recuperação",
        r"(certidao|negativa|distribuidor)[^.;]{0,120}(falencia|recuperacao judicial|insolvencia|concordata)|(falencia|insolvencia)[^.;]{0,80}(distribuidor|certidao)|recuperacao (judicial|extrajudicial)[^;]{0,120}(demonstr|comprov|apresent)"),
    "balanco": ("economica", "Balanço patrimonial e demonstrações", r"balancos? patrimonia(l|is)|demonstrac(ao|oes) contabe(l|is)|balanco de abertura"),
    "indices": ("economica", "Índices contábeis (LG, SG, LC)", r"liquidez (geral|corrente)|solvencia geral|indices? (contabeis|economic)|endividamento (total|geral)|indice de endividamento"),
    "capital_minimo": ("economica", "Capital social ou patrimônio líquido mínimo",
        r"(capital (social )?minimo|patrimonio liquido)|capital (social )?(integralizado|circulante liquido)|comprovac\w+ d[oe] capital social"),
    "garantia_proposta": ("economica", "Garantia de proposta", r"garantia (de|da) proposta"),
    "atestado": ("tecnica", "Atestado de capacidade técnica",
        r"atestados?\b|capacidade tecnic[ao]|comprovacao de (aptidao|experiencia|fornecimento anterior)|capacitacao tecnic"),
    "conselho": ("tecnica", "Registro em conselho profissional",
        r"\b(crea|cau|crm|crf\b(?=[^.;]{0,40}farmac)|cra|crn|coren|cft|oab|crmv|crq)\b|\bcrc\b(?=[^;]{0,80}contab)|(contab|contador)[^;]{0,80}\bcrc\b|conselho (regional|profissional|de classe)|entidade profissional"),
    "responsavel_tecnico": ("tecnica", "Responsável técnico / equipe",
        r"responsavel tecnico|responsaveis tecnicos|profissional (de nivel superior|habilitado|detentor)|acervo tecnico|\bcat\b|equipe tecnica|pessoal tecnico"),
    "licenca": ("tecnica", "Alvará, licença ou autorização de funcionamento",
        r"alvara|licenca (sanitaria|de funcionamento|ambiental|de operacao)|autorizacao de funcionamento(?! no brasil)|(ato|registro) (ou|de) autorizacao para|autorizacao para o exercicio|\bafe\b|\banvisa\b|vigilancia sanitaria|certificado de operador|\banac\b|autorizacao (da|do) policia federal"),
    "vistoria": ("tecnica", "Vistoria / visita técnica ou declaração",
        r"vistoria|visita tecnica|conhecimento[^.;]{0,60}(condicoes locais|local|condicoes e peculiaridades)|condicoes locais"),
    "certificacao": ("tecnica", "Certificação / carta do fabricante",
        r"certificac(ao|oes)|certificado (de|valido)[^.;]{0,30}(parceria|conformidade|inmetro)|\binmetro\b|\biso \d|carta (oficial )?(do|de|emitida pelo) fabricante|declaracao d[ao] fabricante|parceir[ao] oficial"),
    "menor": ("declaracao", "Declaração: não emprega menor",
        r"xxxiii|menor(es)? de (18|16|dezoito|dezesseis|14|quatorze)|(emprego|mao de obra|trabalho) d[eo] menor|nao emprega menor|trabalho (noturno|infantil)"),
    "reserva_cargos": ("declaracao", "Declaração: reserva de cargos PcD/reabilitado",
        r"reserva (legal )?de (cargos|vagas)|reabilitad[oa]s? da previdencia|pessoas? com deficiencia|declara\w*[^.;]{0,60}(acessibilidade|art\.? 93\b)"),
    "custos_trabalhistas": ("declaracao", "Declaração: integralidade dos custos trabalhistas", r"integralidade dos custos"),
    "me_epp": ("declaracao", "Declaração/enquadramento ME/EPP",
        r"(declara\w*|enquadramento|comprova\w*|condicao)[^.;]{0,120}(microempresa|empresa de pequeno porte|\bme/epp\b|\bepp\b|lei complementar[^\d]{0,6}123)|limite de faturamento|limite[^.;]{0,30} art\.? 4o?\b|(usufru|benefici)[^;]{0,60}lei complementar[^;]{0,160}certidao simplificada"),
    "idoneidade": ("declaracao", "Declaração: idoneidade / sem fato impeditivo",
        r"fatos? (impeditiv|supervenient)|declara\w*[^.;]{0,120}(artigo|art\.?) 14\b|declara\w*[^.;]{0,80}(nao (esta|se) enquadra|impedid[ao])|declara\w*[^.;]{0,100}(idoneidade|inidone|impediment|impeditiv)|inidone\w*[^.;]{0,60}declara"),
    "proposta_independente": ("declaracao", "Declaração: proposta independente", r"elaboracao independente|declaracao (de )?(proposta )?independente|proposta[^.;]{0,40}de forma independente"),
    "trabalho_forcado": ("declaracao", "Declaração: sem trabalho forçado/degradante", r"trabalho (forcado|degradante)|analogo a? ?d?e? escrav"),
    "parentesco": ("declaracao", "Declaração: sem vínculo com agentes públicos", r"declara\w*[^.;]{0,200}(parente|vinculo|servidor publico|cargo politico|nepotismo|conflito de interesse)|nao possui[^.;]{0,20} em seu quadro[^.;]{0,60}(servidor|dirigente|agente publico)|pessoa ligada a[^;]{0,120}parentesco"),
    "atende_requisitos": ("declaracao", "Declaração: atende aos requisitos de habilitação",
        r"declara\w*[^.;]{0,120}(atend\w+|cumpr\w+)[^.;]{0,60}(requisitos (de|para|e condicoes|exigidos|do edital)|exigencias (de habilit|do edital|editalicias|do instrumento))"),
    "outro_documento": ("outro", "Documento ou declaração sem tipo conhecido", r"(?!)"),
    "sicaf": ("cadastro", "Cadastro no SICAF ou registro cadastral", r"\bsicaf\b|registro cadastral|certificado de registro cadastral"),
}  # fmt: skip
PADROES = {k: re.compile(v[2]) for k, v in TIPOS.items()}

# começo típico de um documento pedido numa lista: "c) Prova de …", "8.12. Ato de …"
PEDIDO = re.compile(
    r"^\W*(?:(?:\d{1,3}\.?)+|[a-z]{1,3})?\s*[-–).:]*\s*(?:apresenta\w+ (?:de |da |do )?)?(?:copias? |provas? |certid|comprova|declarac|atestad|"
    r"registro |cedula|procurac|ato constit|estatuto|balanco|inscric|sociedade |empresario individual|pessoa (fisica|juridica)|garantia de proposta|alvara|autoriza|certific|licenc|ato d|ata |carta |relacao |termo de comp|compromisso)"
)
# documento que nenhum tipo conhece, pedido com todas as letras
OUTRO = re.compile(
    r"(apresentar|apresentacao d[ea]) (uma )?(declarac|comprovante|relacao)|declaracao (formal )?(do licitante )?de (que|disponibilidade)|contrato de consorcio|compromisso (publico|particular)[^.;]{0,40}constituicao"
    r"|^\W*(?:[\d.]+|[a-z]{1,4}\))?\W*(seguro (reta|de casco|de responsab)|quadro de socios|(a )?relacao d[oe]s? (cooperad|compromiss))|(no caso de|se) [^:;]{3,45}: (declarac|matricula|certid|registro|comprova)"
)
DEVER = re.compile(
    r"\bdever(a|ao|ia)\b|\bdeve(m|ndo)?\b|sob pena|obrigat|\bexig|apresenta(r|cao|do|ndo)|comprova(r|cao|nte|ndo)"
    r"|\bvedad|nao (sera|serao|podera|poderao) (admit|aceit|particip|permit)|inabilita|desclassifica|\bprova de|e dever"
)
FORTE = re.compile(
    r"sob pena|inabilita|desclassifica|\bdever(a|ao)\b|\bdeve(m|ndo)?\b|obrigat|\bvedad|e dever"
)
DISPENSA_FORTE = re.compile(
    r"nao (sera|serao|e|ha|havera) (exigid|necessari|obrigatori|exigencia)|dispensad|facultad|mera faculdade|\bfaculta(-se)? (a|ao|as|aos)\b"
)
# "poderão deixar de apresentar os documentos que constem no CRC": faculdade, e não exigência
FACULDADE = re.compile(r"poder(a|ao) (deixar de apresentar|ser dispensad|optar por nao apresentar)|(caso|se) (o |a )?(licitante|empresa|proponente) opt(e|ar) por utilizar|(ficam?|estao|estarao) (dispensad|desobrigad)[oa]s? d[ae] apresenta")
SE_FOR = re.compile(r"^\W*(?:[a-z]{1,3}\W|[\d.]+)?\W*(caso|se) (a |o )?(licitante|empresa|proponente|interessad[oa]) (tenha|possua|possuir|tiver|seja|for|mantenha) ")
# a cláusula pede o documento, e não só fala dele
PEDE = re.compile(
    r"\bprova d[eao]\b|(devera(o)?|deve(m)?|obrigad[oa] a|necessari[oa]|exigid[oa]s?|exigir-se-a|sera(o)?|mediante|por meio d[ae]|atraves d[ae]) (\w+ ){0,3}?(apresent|comprov|declar|exigid|demonstr|envi|encaminh|junt|anex|possuir|ter |estar )"
    r"|\bapresenta(r|cao)\b|\bdeclar(a|ar|o|amos|ando|em)\b|\bdeclaracao\b|\bcomprova(r|cao)\b|\bpossuir\b|sob pena"
)
ITEM = re.compile(r"^\W*(?:(?:\d{1,3}\.?)+|[a-z]{1,5}(?:\.\d+)*)\s*[-–).:]")
DISPENSA = re.compile(
    r"(nao (sera|serao|e|ha|havera) (exigid|necessari|obrigatori|exigencia))|dispensad|facultad|facultativ|quando (exigid|for o caso|cabivel)|se for o caso"
)
# cláusula sobre os documentos (validade, forma, prazo de envio), e não uma exigência deles
PROCEDIMENTO = re.compile(
    r"poderao? ser (substitu|apresentad)|somente (sera|serao|havera)|meio legal de prova|prazo de validade|sera(o)? (inabilitad|convocad|verificad[ao] (por meio|mediante))"
    r"|na hipotese de|diligencia|sera(o)? (admitid|aceit)[oa]s?|posterior ao julgamento|para efeito de (contratacao|assinatura)|nao (sera|serao) (aceit|admitid)|infracao|sancoes|multa"
    r"|regularidade fiscal[^.;]{0,30} d[ao]s (microempresas|me\b)|devera ?\(?(ao)?\)? (referir|dizer respeito)|quando a fase de habilitacao|justifica-se|conferir a exatidao|observara o disposto|tenha utilizado a prerrogativa|autorizad[oa]s? a substituir|deve(m|rao)? (constar|ter sido)"
    r"|entende-se por|nao afastara|licitante que optar|opte por nao|optar por nao|com base no limite|nao adotar um dos tipos|nao se aplica|limitar-se-a|(solicitad|exigid|prevista|referid)[ao]s? (no|na|nos) (item|inciso|subitem|alinea)s? anterior"
    r"|sera analisad|visa assegurar|^\W*[\d.]* ?na assinatura do contrato|legitimidade d|em nome d[ao] (matriz|filial|licitante|proponente)|restricao n[ao] |deverao? (referir|dizer respeito)|podem ser apresentad|poderao substituir|somente sera exigid"
)
TITULO_HAB = re.compile(
    r"^\W*[\d.]*\W*(documentos? (de|para|relativos? a) (a )?(habilita|qualifica|regularidade)|(da )?habilitacao (juridica|fiscal|tecnica|economic)|(da )?qualificacao (tecnica|economic))"
)
HAB_SECAO = re.compile(
    r"habilita|qualificacao|regularidade|documentos? (de|para|exigid)|declarac|criterios? de selecao|selecao do fornecedor"
)
FORA_SECAO = re.compile(
    r"sanc|infrac|penalidad|pagamento|rescis|extincao|recurso|obrigac|vigencia|reajust|fiscaliza|gestao do contrato|liquidacao|impugna"
)

TEMAS = {
    "pagamento": r"pagamento|nota fiscal|fatura|liquidacao da despesa|retenc",
    "sancao": r"multa|sanc|penalidad|infrac|impediment|inidone",
    "proposta_e_lances": r"proposta|lance|preco|cotac|desempate|exequib|planilha",
    "execucao_e_entrega": r"entreg|execuc|fornec|servico|garantia|instala|equipament|material|produto|transport|substitu",
    "contrato_e_ata": r"contrat|\bata\b|vigencia|reajust|rescis|extinc|adjudica|homologa|prorroga",
    "recurso_e_impugnacao": r"recurso|recorr|impugna|esclareciment|contrarraz",
    "sessao_e_sistema": r"sessao|sistema|pregoeiro|agente de contratacao|chave|senha|licitante|credencia",
    "obrigacoes": r"contratad[ao]|contratante|fiscal|obrigac|responsab",
    "especificacao": r"solucao|possuir|suport|permitir|modulo|interface|software|funcionalidade|compativel|especificac|caracteristic|minim[oa]|prova de conceito|amostra|medi(da|cao)|tecnic|qualidade",
    "publicacao_e_prazos": r"horario|dias uteis|publica(d|c)|divulga|diario oficial|pncp|autoridade competente|consorcio|estrangeir|lei (n|federal)|decreto|art\\.",
    "dados_e_etica": r"lgpd|dados pessoais|sigilo|anticorrup|sustentab|ambient",
}
TEMAS = {k: re.compile(v) for k, v in TEMAS.items()}


@dataclass
class Exigencia:
    tipo: str
    situacao: str  # exigido | revisar
    motivo: str
    clausula: Clausula
    trecho: str
    origem: str = "regra"

    def to_dict(self) -> dict:
        return {
            "tipo": self.tipo, "grupo": TIPOS[self.tipo][0], "nome": TIPOS[self.tipo][1],
            "situacao": self.situacao, "motivo": self.motivo, "origem": self.origem,
            "fonte": self.clausula.citar(self.trecho),
        }  # fmt: skip


@dataclass
class Resultado:
    exigencias: list[Exigencia] = field(default_factory=list)
    nao_encontrados: list[str] = field(default_factory=list)
    destinos: dict[str, str] = field(default_factory=dict)
    sem_destino: list[Clausula] = field(default_factory=list)
    dispensas: list[Clausula] = field(default_factory=list)
    paginas_inseguras: list[tuple[str, int, str]] = field(default_factory=list)

    @property
    def cobertura(self) -> float:
        n = len(self.destinos)
        return (n - len(self.sem_destino)) / n if n else 0.0

    def por_tipo(self) -> dict[str, list[Exigencia]]:
        out: dict[str, list[Exigencia]] = {}
        for e in self.exigencias:
            out.setdefault(e.tipo, []).append(e)
        return out


def _limpo(texto: str) -> str:
    """Dobra e conserta o que a extração deixa: ligadura "^(fi)" e número "7 . 5 ."."""
    t = re.sub(r"\^\((\w{1,3})\)", r"\1", dobrar(texto))
    return re.sub(r"^(\d{1,2}) ?\. ?(\d{1,2}) ?\.", r"\1.\2.", t)


def _trecho(c: Clausula, m: re.Match) -> str:
    """Um trecho literal da cláusula em volta do que casou. A dobra pode mudar o tamanho do
    texto; a posição, então, é proporcional."""
    escala = len(c.texto) / max(1, len(m.string))
    a = max(0, int(m.start() * escala) - 120)
    b = min(len(c.texto), int(m.end() * escala) + 200)
    if a:
        a = c.texto.find(" ", a, b) + 1 or a
    if b < len(c.texto):
        b = c.texto.rfind(" ", a, b) if " " in c.texto[a:b] else b
    t = c.texto[a:b]
    return t if citacao_valida(t, c) else c.texto[:400]


def _troca(t: str, tipos: list[str]) -> set[str]:
    """Tipos que só parecem pedidos: o texto cita um documento para explicar o outro."""
    fora = set()
    if "licenca" in tipos and re.search(r"decreto de autorizacao|estrangeir", t):
        fora.add("licenca")
    if (
        "indices" in tipos
        and "capital_minimo" in tipos
        and re.search(r"(inferior|menor|nao atingir)", t)
    ):
        fora.add("indices")
    if (
        "ato_constitutivo" in tipos
        and ({"falencia", "atestado"} & set(tipos))
        and not re.search(r"ato constitutivo|registro comercial", t)
    ):
        fora.add("ato_constitutivo")
    if (
        "fazenda_municipal" in tipos
        and "fazenda_estadual" in tipos
        and re.search(r"\bicms\b|circulacao de mercadorias", t)
    ):
        if not re.search(r"fazendas?[^.;]{0,60}(municipa(l|is)\b|do municipio)|\biss(qn)?\b", t):
            fora.add("fazenda_municipal")
    if "certificacao" in tipos and (t.count(" | ") >= 2 or re.search(r"\bselo (procel|inmetro)|btu|\bvolts?\b|\b(110|127|220|380) ?v\b|garantia minima", t)):
        fora.add("certificacao")  # descrição do produto: o selo é do item, e não um papel da empresa
    if "menor" in tipos and re.search(r"condenad[oa][^;]{0,160}trabalho infantil", t):
        fora |= {"menor", "trabalho_forcado"}  # quem não pode participar, e não a declaração
    if "certificacao" in tipos and re.search(r"icp-? ?brasil|certificac(ao|oes) (digital|eletronica|disponibilizada)", t) and not re.search(r"\biso \d|inmetro|fabricante", t):
        fora.add("certificacao")  # assinatura digital
    if "fazenda_estadual" in tipos and re.search(r"fazendas? (publicas? )?municipa(l|is) (e|ou|e/ou) (do )?distrital", t) and not re.search(r"estadu|\bestados?\b|\bicms\b", t):
        fora.add("fazenda_estadual")
    if "idoneidade" in tipos and re.search(r"^\W*(?:[\d.]+|[a-z]{1,4})?\W*(a sancao de )?declaracao de inidoneidade (para|de) (licitar|participar)|\bsancao de (impedimento[^.;]{0,40})?declaracao de inidoneidade|(apresentar|prestar) declaracao (ou documentacao )?falsa|(transcurso do prazo|reabilitacao)[^;]{0,200}(penalidade|sancao)|no caso de (impedimento|declaracao de inidoneidade)|documentacao falsa", t):
        fora.add("idoneidade")  # a punição, e não a declaração
    if "idoneidade" in tipos and re.search(r"fatos? superven", t) and not re.search(r"declar|impeditiv|inidone", t):
        fora.add("idoneidade")
    if {"conselho", "atestado"} <= set(tipos) and re.search(
        r"(certidao|certidoes|atestado)[^;]{0,200}(pel[oa]s?|por) (respectiv[oa]s? )?(conselho|entidade) profissional",
        t,
    ):
        if not re.search(
            r"(registro|inscricao|inscrit[oa]|registrad[oa]s?)[^.;]{0,40}(conselho|entidade|\bcrea\b|\bcau\b|\bcra\b)",
            t,
        ):
            fora.add("conselho")
    if (
        "fazenda_federal" in tipos
        and re.search(r"\bcadin\b|inatividade", t)
        and not re.search(
            r"fazenda (publica )?(nacional|federal)|tributos federais|divida ativa", t
        )
    ):
        fora.add("fazenda_federal")
    if (
        "fazenda_estadual" in tipos
        and re.search(r"conselho regional", t)
        and not re.search(r"fazenda", t)
    ):
        fora.add("fazenda_estadual")
    if "licenca" in tipos and re.search(r"cadastro de contribuintes", t):
        fora.add("licenca")
    if "licenca" in tipos and (
        re.search(r"registro d[oe] (produto|medicamento)|medicamento|item cotado|produto cotado", t)
    ):
        if not re.search(r"alvara|licenca|\bafe\b|autorizacao de funcionamento", t):
            fora.add("licenca")
    if "atestado" in tipos and re.search(r"atestado (mediante|por meio de) declaracao", t):
        fora |= {"atestado", "responsavel_tecnico"}
    if "me_epp" in tipos and re.search(r"certidao simplificada", t):
        fora.add("ato_constitutivo")
    if "cooperativa" in tipos and re.search(r"ata d[ae] fundacao", t):
        fora.add("cooperativa")
    if "cooperativa" in tipos and not re.search(
        r"^.{0,120}(cooperad|5\.?764|drsci|quotas-partes|cooperativa)", t
    ):
        fora.add("cooperativa")
    if {"procuracao", "identidade"} & set(tipos) and not re.search(
        r"(^|; ?).{0,110}(procurac|mandato|identidade|identificacao|\brg\b|credenciamento)", t
    ):
        fora |= {"procuracao", "identidade"}
    return fora


def _rebaixa(t: str, tipos: list[str]) -> set[str]:
    """Tipos citados como fonte, conteúdo ou resumo de outra exigência: a pessoa confere."""
    x = set()
    if re.search(
        r"(sera|serao) (aferid|comprovad|demonstrad|verificad)[^:]{0,80}(apresentacao|documentos)[^:]{0,60}:$",
        t,
    ):
        x |= set(tipos)
    if {"balanco", "capital_minimo"} <= set(tipos) and re.search(
        r"(por base|por meio d[ae] apresentacao|com base|extraid|apurad|calculad)[^.;]{0,30}balanco",
        t,
    ):
        x.add("balanco")
    if "capital_minimo" in tipos and re.search(r"(doze avos|compromissos assumidos)", t):
        x.add("capital_minimo")
    if "indices" in tipos and re.search(r"atestado (mediante|por meio de) declaracao", t):
        x.add("indices")
    if "atestado" in tipos and re.search(
        r"(atestado|certida)[^.;]{0,60}dever\S* (conter|ser (assinad|emitid|apresentad))", t
    ):
        x.add("atestado")
    if "balanco" in tipos and re.search(r"balanco (patrimonial )?deve\w* (ser|estar|vir) ", t):
        x.add("balanco")
    if "idoneidade" in tipos and re.search(
        r"^\W*(?:[\d.]+|[a-z]{1,4}\))?\W*declaracao de inidoneidade", t
    ):
        x.add("idoneidade")
    return x


# frase que abre uma lista cujos itens não são documentos de habilitação
ABRE_FORA = re.compile(
    r"nao poder(a|ao) (disputar|participar|concorrer)|vedad[oa]s? (a )?(participa|de participar)|(contratad[oa]|fornecedor)[^.;]{0,60}(devera|deve)[^.;]{0,60}(entregar|apresentar|encaminhar)|(pagamento|nota fiscal|fatura)[^;]{0,160}:$"
)
FALA_HAB = re.compile(r"licitante|proponente|para fins de habilita|documentos de habilita")


def _situacao(c: Clausula, t: str, contexto: bool) -> tuple[str, str] | None:
    if not c.confiavel:
        return "revisar", "página com extração insegura"
    pedido = bool(PEDIDO.search(t))
    if FACULDADE.search(t):
        return ("revisar", "substitui documentos se a empresa já tiver; não é obrigatório") if contexto else None
    if SE_FOR.search(t):
        return "revisar", "só para quem se encaixa na condição do trecho"
    if DISPENSA_FORTE.search(t) or (DISPENSA.search(t) and not pedido):
        return "revisar", "condicional ou possível dispensa"
    if PROCEDIMENTO.search(t) and not re.search(
        r"^\W*(?:[a-z]{1,3}|[\d.]+)?\W*(copia d\w )?(prova d|certid|certificado de regularidade|atestado)", t
    ):
        return (
            ("revisar", "trata do documento, mas parece regra de procedimento")
            if contexto
            else None
        )
    if contexto:
        if pedido or PEDE.search(t) or (ITEM.search(t) and len(t) < 400):
            return "exigido", "exigência em seção de habilitação"
        return "revisar", "cita o documento em seção de habilitação, sem pedir com clareza"
    if pedido or DEVER.search(t) and re.search(r"licitante|proponente|empresa|habilita", t):
        return "revisar", "exigência fora da seção de habilitação"
    return None


FONTES = ("edital", "termo_referencia", "outro", "declaracao")


def analisar(docs: list[Documento]) -> Resultado:
    r = Resultado()
    for d in docs:
        if d.igual_a:
            continue
        r.paginas_inseguras += [(d.nome, p, m) for p, m in sorted(d.inseguras.items())]
        if d.erro:
            r.paginas_inseguras.append((d.nome, 0, d.erro))
        if d.tipo not in FONTES:
            continue
        na_lista = 0
        abre, abre_n = -99, ""
        herdado = False
        for i, c in enumerate(d.clausulas):
            t, s = _limpo(c.texto), dobrar(c.secao)
            if HAB_SECAO.search(t) and len(t) < 160:
                na_lista = i
                if TITULO_HAB.search(t):
                    abre = -99
            # frase que o PDF partiu em duas: a abertura da lista pode estar na metade anterior
            t0 = t
            if i and t[:1].islower() and d.clausulas[i - 1].texto.rstrip()[-1:] not in ".;:":
                t = _limpo(d.clausulas[i - 1].texto) + " " + t
            filho = i - abre <= 15 and abre_n and c.numero.startswith(abre_n + ".")
            if (
                not filho
                and ABRE_FORA.search(t)
                and (t.endswith(":") or "nao poder" in t or "vedad" in t)
                and not (FALA_HAB.search(t) and t.endswith(":") and "nao poder" not in t)
            ):
                abre, abre_n = i, c.numero
            t = t0
            # dentro da lista: item com número filho do que abriu, ou sem número comparável
            na_fora = 0 < i - abre <= 15 and (
                not abre_n
                or not c.numero
                or "." not in c.numero
                or c.numero.startswith(abre_n + ".")
                or (c.numero == abre_n and re.match(r"\W*[a-z]{1,2}\W", t))  # "a)", "b)" do próprio item
            )
            # contexto: a seção fala de habilitação, ou um título dela passou há pouco
            contexto = bool(
                TITULO_HAB.search(t) or HAB_SECAO.search(s) or (na_lista and i - na_lista <= 12)
            ) and not FORA_SECAO.search(s)
            # a "seção" é o próprio item, ou o cabeçalho da página: vale o que valia antes
            if (
                not contexto
                and herdado
                and (PEDIDO.search(s) or re.search(r"pagina \d+|^protocolo", s))
                and not FORA_SECAO.search(s)
            ):
                contexto = True
            herdado = contexto
            achou = []
            casou = {k: m for k, p in PADROES.items() if len(t) >= 15 and (m := p.search(t))}
            fora, baixa = _troca(t, list(casou)), _rebaixa(t, list(casou))
            for tipo, m in casou.items():
                if tipo in fora:
                    continue
                sit = _situacao(c, t, contexto)
                if sit and sit[0] == "exigido" and tipo in baixa:
                    sit = "revisar", "citado como fonte, conteúdo ou resumo de outra exigência"
                if sit and sit[0] == "exigido" and na_fora:
                    sit = (
                        "revisar",
                        "item de uma lista de vedações, pagamento ou obrigação do contratado",
                    )
                if sit:
                    achou.append(tipo)
                    r.exigencias.append(Exigencia(tipo, *sit, c, _trecho(c, m)))
            if (
                contexto
                and not achou
                and len(t) >= 18
                and not re.search(r"seguintes( documentos)?:$|^\W*certificacao digital: |(impossibilitad|impedid)[oa]s? de (participar|licitar)|\bcondenad[oa] judicialmente|que desempenhe atividade incompat", t)  # abertura de lista, carimbo ou vedação
                and not re.search(r"(declaracao|documentacao|documento)s? (ou \w+ )?fals|\bfraud|declaracao de inidoneidade", t)
                and (
                    OUTRO.search(t)
                    or (len(t) >= 25 and PEDIDO.search(t) and not PROCEDIMENTO.search(t))
                )
            ):
                achou.append("outro_documento")
                r.exigencias.append(
                    Exigencia(
                        "outro_documento",
                        "revisar",
                        "documento pedido em habilitação, sem tipo conhecido",
                        c,
                        c.texto[:400],
                    )
                )
            if (
                len(t) < 400
                and re.search(r"\bnao (sera|serao|havera|ha|se)\b[^.;]{0,40}(exig|necess)", t)
                and re.search(r"(qualificacao|habilitacao) (tecnic|econom)|atestados?\b|balanco patrimonial", t)
            ):
                r.dispensas.append(c)
            if d.tipo not in ("edital", "termo_referencia") or len(t) < 40 or not DEVER.search(t):
                continue
            if achou:
                r.destinos[c.id] = "habilitacao"
            else:
                tema = next((k for k, p in TEMAS.items() if p.search(t)), None)
                r.destinos[c.id] = tema or "sem_destino"
                if (
                    contexto
                    and FORTE.search(t)
                    and not PROCEDIMENTO.search(t)
                    and re.search(r"document|declara|certid|comprova", t)
                ):
                    # obrigação dentro da habilitação que nenhum tipo conhece: a pessoa vê
                    r.destinos[c.id] = "sem_destino"
                    tema = None
                if not tema:
                    r.sem_destino.append(c)
    r.nao_encontrados = [
        k for k in TIPOS if k != "outro_documento" and k not in {e.tipo for e in r.exigencias}
    ]
    return r


def incorporar_modelo(
    r: Resultado, itens: list[dict], clausulas: dict[str, Clausula]
) -> list[dict]:
    """Junta o que um LLM propôs: {"id", "tipo", "trecho"}. Item sem cláusula, com tipo
    desconhecido ou com trecho que não está na cláusula é rejeitado (e devolvido). Item novo
    entra como "revisar": o modelo aponta omissões, não confirma exigências."""
    rejeitados = []
    ja = {(e.tipo, e.clausula.id) for e in r.exigencias}
    for it in itens:
        c = clausulas.get(it.get("id", ""))
        if (
            c is None
            or it.get("tipo") not in TIPOS
            or not citacao_valida(it.get("trecho") or "", c)
        ):
            rejeitados.append(it)
        elif (it["tipo"], c.id) not in ja:
            r.exigencias.append(
                Exigencia(
                    it["tipo"], "revisar", "apontado só pelo modelo", c, it["trecho"], "modelo"
                )
            )
            ja.add((it["tipo"], c.id))
    r.nao_encontrados = [
        k for k in TIPOS if k != "outro_documento" and k not in {e.tipo for e in r.exigencias}
    ]
    return rejeitados


def rotulo(tipo: str) -> str:
    return re.sub(r"^Declaração: (.)", lambda m: m[1].upper(), TIPOS[tipo][1]) if tipo in TIPOS else "Documento"
