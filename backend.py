from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import math
import sqlite3

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- INICIALIZAÇÃO DO BANCO DE DADOS ---
def init_db():
    conn = sqlite3.connect("projetos.db")
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS calculos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            elemento TEXT,
            resultado_as TEXT,
            detalhes TEXT
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# --- MODELOS DE DADOS ---
class DadosViga(BaseModel): vao: float; carga: float; bw: float; h: float; fck: float
class DadosLaje(BaseModel): lx: float; ly: float; carga: float; h: float; fck: float
class DadosPilar(BaseModel): le: float; nk: float; b: float; h: float; fck: float
class DadosFundacao(BaseModel): nk: float; sigma_adm: float; pilar_a: float; pilar_b: float; fck: float
class DadosSalvar(BaseModel): elemento: str; resultado_as: str; detalhes: str

# --- ROTA: SALVAR PROJETO ---
@app.post("/salvar_projeto")
def salvar_projeto(dados: DadosSalvar):
    conn = sqlite3.connect("projetos.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO calculos (elemento, resultado_as, detalhes) VALUES (?, ?, ?)", 
                   (dados.elemento, dados.resultado_as, dados.detalhes))
    conn.commit()
    conn.close()
    return {"sucesso": True}

# --- ROTA: VIGAS ---
@app.post("/calcular_viga")
def calcular_viga(viga: DadosViga):
    mk = (viga.carga * (viga.vao ** 2)) / 8
    md = mk * 1.4
    d = viga.h - 4.0
    fcd = (viga.fck / 10) / 1.4
    fyd = 43.48
    md_cm = md * 100
    
    termo_raiz = 1 - (md_cm / (0.425 * viga.bw * (d ** 2) * fcd))
    if termo_raiz < 0: return {"erro": "Seção insuficiente. O concreto esmaga!"}
    
    x = 1.25 * d * (1 - math.sqrt(termo_raiz))
    As = round(md_cm / (fyd * (d - 0.4 * x)), 2)
    
    vol_concreto = (viga.bw / 100) * (viga.h / 100) * viga.vao
    peso_aco = As * viga.vao * 0.785
    custo = (vol_concreto * 450.00) + (peso_aco * 10.00)

    return {
        "resultado_principal": f"{As} cm²",
        "passo_a_passo": [f"Momento Fletor Md: {round(md,2)} kNm", f"Linha Neutra x: {round(x,2)} cm", f"Volume Concreto: {round(vol_concreto,2)} m³", f"Custo Estimado: R$ {round(custo,2)}"]
    }

# --- ROTA: LAJES ---
@app.post("/calcular_laje")
def calcular_laje(laje: DadosLaje):
    lx = min(laje.lx, laje.ly)
    ly = max(laje.lx, laje.ly)
    alpha = (ly / lx) ** 4
    qx = laje.carga * (alpha / (1 + alpha))
    qy = laje.carga * (1 / (1 + alpha))
    mk_x = (qx * (lx ** 2)) / 8
    mk_y = (qy * (ly ** 2)) / 8

    d = laje.h - 2.5
    fcd = (laje.fck / 10) / 1.4
    
    def calc_armadura(mk):
        md_cm = (mk * 1.4) * 100
        termo = 1 - (md_cm / (0.425 * 100 * (d**2) * fcd))
        if termo < 0: return -1
        x = 1.25 * d * (1 - math.sqrt(termo))
        return round(md_cm / (43.48 * (d - 0.4 * x)), 2)

    as_x = calc_armadura(mk_x)
    as_y = calc_armadura(mk_y)

    if as_x == -1 or as_y == -1: return {"erro": "Espessura da laje insuficiente!"}

    return {
        "resultado_principal": f"As,x: {as_x} cm²/m | As,y: {as_y} cm²/m",
        "passo_a_passo": [f"Carga dir. X: {round(qx,2)} kN/m²", f"Carga dir. Y: {round(qy,2)} kN/m²", f"Momento em X: {round(mk_x,2)} kNm/m"]
    }

# --- ROTA: PILARES ---
@app.post("/calcular_pilar")
def calcular_pilar(pilar: DadosPilar):
    nd = pilar.nk * 1.4
    ac = pilar.b * pilar.h
    fcd = (pilar.fck / 10) / 1.4
    
    if nd > (0.85 * fcd * ac): return {"erro": "Ruptura por compressão excessiva!"}
    
    as_min = max(0.15 * (nd / 43.48), 0.004 * ac)
    i = pilar.h / math.sqrt(12)
    lamb = (pilar.le * 100) / i

    if lamb > 90: return {"erro": f"Pilar esbelto demais (λ={round(lamb,2)}). Risco de flambagem!"}

    return {
        "resultado_principal": f"{round(as_min, 2)} cm²",
        "passo_a_passo": [f"Carga Majorada Nd: {round(nd,2)} kN", f"Área da Seção Ac: {round(ac,2)} cm²", f"Índice de Esbeltez λ: {round(lamb,2)}"]
    }

# --- ROTA: FUNDAÇÃO ---
@app.post("/calcular_fundacao")
def calcular_fundacao(f: DadosFundacao):
    area_necessaria = (f.nk * 1.05) / f.sigma_adm 
    a_p = f.pilar_a / 100
    b_p = f.pilar_b / 100
    delta = (a_p + b_p)**2 - 4 * (a_p * b_p - area_necessaria)
    x = (-(a_p + b_p) + math.sqrt(delta)) / 2
    
    dim_a = math.ceil((a_p + x) * 20) * 5
    dim_b = math.ceil((b_p + x) * 20) * 5
    area_final = (dim_a/100) * (dim_b/100)
    pressao_solo = (f.nk * 1.05) / area_final

    d = (dim_a - f.pilar_a) / 4 
    h = math.ceil(d + 5)
    voo = (dim_a - f.pilar_a) / 200
    momento_sapata = (pressao_solo * voo**2) / 2
    as_sapata = (momento_sapata * 1.4 * 100) / (43.48 * 0.9 * h)
    as_total = round(as_sapata * (dim_b/100), 2)

    return {
        "resultado_principal": f"Base: {dim_a}x{dim_b} cm | As: {as_total} cm²",
        "passo_a_passo": [f"Área Necessária: {round(area_necessaria,2)} m²", f"Pressão no solo: {round(pressao_solo,2)} kPa", f"Altura h: {h} cm"]
    }