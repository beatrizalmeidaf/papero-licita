"""Lê no navegador, com o código da tela de notas a receber, planilhas como as empresas têm: título antes do cabeçalho,
empenho e previsão de pagamento, formato americano, Excel, parcelas, linha com erro, XML. A resposta está escrita à mão.

python benchmark/confere_notas.py http://127.0.0.1:8765/papero-licita
"""
# ruff: noqa
# fmt: off
import base64, datetime as dt, io, os, sys
import openpyxl
from openpyxl.styles import Font
from playwright.sync_api import sync_playwright

C = {}
def poe(n, dados, espera): C[n] = (dados if isinstance(dados, bytes) else dados.encode(), espera)
N=lambda num,em,v,ve='',pg=None,vp=None:[num,em,ve,v,pg,vp]
# 1 BR, ponto e vírgula, título antes, empenho e previsão que não podem ser confundidos, linha de total
poe('erp.csv',"Relatório de faturamento;;;;;;;\nEmpresa: Exemplo Ltda;;Período: 2026;;;;;\n;;;;;;;\nNota de empenho;Nº NF;Contrato;Data de emissão;Vencimento;Valor do contrato;Valor bruto;Valor líquido;Previsão de pagamento;Status\n2026NE000123;1501;12/2026;05/10/2026;04/11/2026;1.200.000,00;100.000,00;\"R$ 88.450,37\";30/12/2026;Aberta\n2026NE000123;1502;12/2026;05/11/2026;05/12/2026;1.200.000,00;100.000,00;88.450,37;15/01/2027;Aberta\n2026NE000124;1503;12/2026;06/11/2026;06/12/2026;1.200.000,00;10,00;9,05;;Cancelada\n;;;TOTAL;;;200.000,00;176.900,74;;\n",
 [N('1501','2026-10-05',88450.37,'2026-11-04'),N('1502','2026-11-05',88450.37,'2026-12-05')])
# 2 americano
poe('us.csv','Invoice nota,Data emissao,Vencimento,Valor,Data do pagamento,Valor pago\nA-1,12/01/2026,12/31/2026,"1,234.56",,\nA-2,10/15/2026,11/14/2026,"12,000.00",11/20/2026,"11,000.00"\nA-3,11/02/2026,12/02/2026,950.5,,\n',
 [N('A-1','2026-12-01',1234.56,'2026-12-31'),N('A-2','2026-10-15',12000.0,'2026-11-14','2026-11-20',11000.0),N('A-3','2026-11-02',950.5,'2026-12-02')])
# 3 latin-1 com tab, sem vencimento, data por extenso curta, milhar sem centavo
poe('latin.txt','Número\tEmissão\tValor a receber\tCNPJ do órgão\n77\t3/9/26\t1.234\t01.612.092/0001-23\n78\t15-out-2026\t1.234.567,8\t1612092000123\n'.encode('latin-1'),
 [N('77','2026-09-03',1234.0),N('78','2026-10-15',1234567.8)])
# 4 erros por linha: data impossível, negativo, futuro, vence antes, sem valor
poe('erros.csv','nota;emissao;vencimento;valor\n1;31/02/2026;;10,00\n2;01/10/2026;;-50,00\n3;01/10/2026;;(1.234,56)\n4;01/10/2026;30/09/2026;10,00\n5;01/10/2026;;\n6;01/10/2026;45/10/2026;10,00\n7;01/10/2026;;1.234,5\n8;01/01/2099;;5,00\n9;01/10/2026;;12.34.5\n',[N('7','2026-10-01',1234.5)])
# 5 parcelas da mesma nota e linha repetida
poe('parcelas.csv','nota;emissao;vencimento;valor\n10;01/10/2026;30/11/2026;500,00\n10;01/10/2026;31/10/2026;500,00\n10;01/10/2026;31/10/2026;500,00\n11;02/10/2026;;1,10\n',
 [N('10 parc. 1','2026-10-01',500.0,'2026-10-31'),N('10 parc. 2','2026-10-01',500.0,'2026-11-30'),N('11','2026-10-02',1.1)])
# 6 Excel: aba escondida e aba de resumo antes, título, data de verdade, número de verdade, fórmula, data em texto
w=openpyxl.Workbook(); r=w.active; r.title='Resumo'; r['A1']='Total geral'; r['B1']=123
h=w.create_sheet('velha'); h.append(['nota','emissao','valor']); h.append([999,dt.date(2020,1,1),1]); h.sheet_state='hidden'
a=w.create_sheet('Notas'); a['A1']='Faturamento 2026'; a.merge_cells('A1:F1'); a.append([]); a.append(['NF-e','Dt. Emissão','Dt. Vencimento','Vlr. NF (R$)','Vlr. Líquido (R$)','Dt. Pagamento','Contrato nº'])
a.append([2001,dt.date(2026,8,3),dt.date(2026,9,2),20000,17850.33,dt.date(2026,10,9),'45/2025']); a.append([2002,dt.datetime(2026,9,1,14,30),dt.date(2026,10,1),20000.004,17850.335,None,'45/2025']); a.append(['2003','02/10/2026','01/11/2026',20000,'17.850,33',None,'45/2025'])
a['A4'].font=Font(bold=True); a['E4'].number_format='#,##0.00'; a['B4'].number_format='dd/mm/yyyy'; a['B5'].number_format='d "de" mmm yy'
b=io.BytesIO(); w.save(b); poe('notas.xlsx',b.getvalue(),[N('2001','2026-08-03',17850.33,'2026-09-02','2026-10-09'),N('2002','2026-09-01',17850.34,'2026-10-01'),N('2003','2026-10-02',17850.33,'2026-11-01')])
# 7 Excel com calendário de 1904
w=openpyxl.Workbook(); w.epoch=openpyxl.utils.datetime.CALENDAR_MAC_1904; a=w.active; a.append(['Nota','Emissão','Valor']); a.append([5,dt.date(2026,12,1),0.1]); b=io.BytesIO(); w.save(b); poe('mac.xlsx',b.getvalue(),[N('5','2026-12-01',0.1)])
# 8 NF-e em três parcelas
nfe=lambda n,dups:f'<?xml version="1.0"?><nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe><ide><nNF>{n}</nNF><dhEmi>2026-10-10T08:00:00-03:00</dhEmi></ide><emit><CNPJ>11111111000191</CNPJ></emit><dest><CNPJ>01612092000123</CNPJ></dest><total><ICMSTot><vNF>1000.00</vNF></ICMSTot></total><cobr>{dups}</cobr></infNFe></NFe></nfeProc>'
dup=lambda d,v:f'<dup><nDup>1</nDup><dVenc>{d}</dVenc><vDup>{v}</vDup></dup>'
poe('nfe3.xml',nfe(300,dup('2026-11-10','333.33')+dup('2026-12-10','333.33')+dup('2027-01-10','333.34')),[N('300 parc. 1','2026-10-10',333.33,'2026-11-10'),N('300 parc. 2','2026-10-10',333.33,'2026-12-10'),N('300 parc. 3','2026-10-10',333.34,'2027-01-10')])
poe('nfe0.xml',nfe(301,''),[N('301','2026-10-10',1000.0)])
# 9 ABRASF com uma cancelada
ab=lambda n,v,c='':f'<CompNfse><Nfse><InfNfse><Numero>{n}</Numero><DataEmissao>2026-10-02T10:00:00</DataEmissao><ValoresNfse><ValorLiquidoNfse>{v}</ValorLiquidoNfse></ValoresNfse><DeclaracaoPrestacaoServico><ValorServicos>999</ValorServicos><TomadorServico><Cnpj>01612092000123</Cnpj></TomadorServico></DeclaracaoPrestacaoServico></InfNfse></Nfse>{c}</CompNfse>'
poe('abrasf.xml','<ConsultarNfseResposta xmlns="http://www.abrasf.org.br/nfse.xsd"><ListaNfse>'+ab(21,'890.55')+ab(22,'100.00','<NfseCancelamento><Confirmacao/></NfseCancelamento>')+'</ListaNfse></ConsultarNfseResposta>',[N('21','2026-10-02',890.55)])
# 10 sem as colunas
poe('ruim.csv','a;b;c\n1;2;3\n',None)

NUMEROS = {'1.234,56':1234.56,'1,234.56':1234.56,'-1.234,56':-1234.56,'(1.234,56)':-1234.56,'R$ -5,00':-5,'- R$ 5,00':-5,'1.234,56-':-1234.56,'1234.5':1234.5,'1.234':1234,'1,234,567':1234567,'1.234.567':1234567,'0,1':.1,'R$\u00a01.000,00':1000,'12.34.5':None,'1.23,4':None,'0.075':0.075,'':0}
JS = '''async([b,n])=>{try{const f=new File([Uint8Array.from(atob(b),c=>c.charCodeAt(0))],n),T=await lerNotas(f),hj=hojeISO();const L=T.filter(x=>!x.cancelada&&!x.repetida&&x.numero&&x.emissao&&x.valor>0&&!x.semData&&x.emissao<=hj&&!(x.vencimento&&x.vencimento<x.emissao));return{lido:T.lido||'',L:L.map(x=>[x.numero,x.emissao,x.vencimento||'',x.valor,x.pago_em||null,x.valor_pago||null])}}catch(e){return{erro:e.message}}}'''


def main(url):
    ruins = 0
    with sync_playwright() as p:
        g = p.chromium.launch(executable_path=os.environ.get("CHROMIUM")).new_page()
        g.goto(url)
        for _ in range(100):  # a segurança da página não deixa esperar com wait_for_function
            if g.evaluate("()=>typeof lerNotas==='function'&&typeof EU==='object'&&!!EU?.hoje"):
                break
            g.wait_for_timeout(200)
        for n, (dados, e) in C.items():
            r = g.evaluate(JS, [base64.b64encode(dados).decode(), n])
            if (r.get("L") is not None) if e is None else sorted(r.get("L") or [], key=str) != sorted(e, key=str):
                ruins += 1
                print(n, r, "esperado", e)
        for k, v in NUMEROS.items():
            r = g.evaluate("v=>{const n=lerNumero(v);return Number.isNaN(n)?null:n}", k)
            if r != v:
                ruins += 1
                print("número", repr(k), r, "esperado", v)
        # valor ilegível tem de aparecer entre as linhas de fora, e não passar por repetida; a linha de total não é nota
        r = g.evaluate("async()=>(await lerNotas(new File(['nota;emissao;valor\\n1;01/10/2026;abc\\n2;01/10/2026;x\\nTotal;;30,00\\n'],'a.csv'))).map(x=>[x.numero,!!x.repetida])")
        if r != [["1", False], ["2", False]]:
            ruins += 1
            print("ilegível", r)
    print(f"{len(C)} arquivos e {len(NUMEROS)} números, {ruins} errados")
    raise SystemExit(bool(ruins))


main(sys.argv[1])
