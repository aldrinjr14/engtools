# -*- coding: utf-8 -*-
"""Traçado dos conduítes entre dois elementos, sem depender do Revit.

Tudo em METROS; aqui o z é absoluto (cota do projeto, não a altura do piso).

Ideia: cada elemento tem conectores (posição + direção de saída). O traçado sai
de um conector, chega à cota do trecho horizontal, vai em linha reta até o
outro elemento e entra num conector dele. Todas as combinações de conectores
são testadas e vence a de menor custo (comprimento + curvas + desvios).
"""
import math

from engtools.eletrica import modelo as m

MEIOS = ("forro", "piso", "parede")
NOMES_MEIO = {"forro": u"Pelo forro", "piso": u"Pelo piso", "parede": u"Pela parede"}

SAIDA_MINIMA = 0.20       # trecho reto ao sair de um conector lateral, antes da curva (m)
SOBRA_RETA = 0.02         # sobra de tubo reto além das curvas, em cada trecho (m)
# Quanto a cota pode se ajustar à altura dos conectores: (para baixo, para cima), em m.
# Pelo piso só pode descer mais; pelo forro, quase só subir. Nunca fica no meio do ambiente.
DESVIO_COTA = {"forro": (0.10, 0.40), "piso": (0.40, 0.02), "parede": (0.02, 0.02)}
MESMA_PAREDE = 0.10       # afastamento máximo entre pontos da mesma parede (m)
ANGULO_MAXIMO = 90.5      # as curvas de conduíte vão até 90 graus
ANGULO_RETO = 0.2         # abaixo disso os dois trechos são um só (graus)
CUSTO_CURVA = 0.6         # cada curva "vale" 60 cm de tubo na comparação
CUSTO_FUNDO = 1.0         # evita sair pelo fundo da caixa, para trás da parede


class Conector(object):
    """Saída de conduíte de um elemento. chave = None se não for um conector real."""

    def __init__(self, chave, pos, direcao, livre=True, superficie=False):
        self.chave = chave
        self.pos = pos
        c = math.sqrt(sum(v * v for v in direcao)) or 1.0
        self.direcao = tuple(v / c for v in direcao)
        self.livre = livre
        self.superficie = superficie  # face de quadro: aceita vários conduítes, sem conexão


class Elemento(object):
    """Ponto elétrico ou quadro que pode receber conduíte."""

    def __init__(self, id, tipo, nome, pos, ambiente=None, rotacao=0.0, conectores=None):
        self.id = id
        self.tipo = tipo          # tipos de modelo.TIPOS ou "quadro"
        self.nome = nome
        self.pos = pos            # (x, y, z)
        self.ambiente = ambiente
        self.rotacao = rotacao
        self.conectores = conectores or []


class Rota(object):
    def __init__(self, pontos, inicio, fim, cota):
        self.pontos = pontos      # [(x, y, z)] do primeiro ao segundo elemento
        self.inicio = inicio      # Conector usado em cada ponta
        self.fim = fim
        self.cota = cota          # z do trecho horizontal

    @property
    def comprimento(self):
        return sum(_dist(a, b) for a, b in zip(self.pontos, self.pontos[1:]))

    @property
    def curvas(self):
        return max(0, len(self.pontos) - 2)

    def perfil(self):
        """[(s, z)]: s = distância percorrida em planta."""
        s = 0.0
        saida = [(0.0, self.pontos[0][2])]
        for a, b in zip(self.pontos, self.pontos[1:]):
            s += math.hypot(b[0] - a[0], b[1] - a[1])
            saida.append((s, b[2]))
        return saida


class Ligacao(object):
    """Um conduíte pedido pelo usuário (só existe na pré-visualização)."""

    def __init__(self, a, b, meio, tipo_id=None, diametro=None, raio=0.12, medida=None):
        self.a = a
        self.b = b
        self.meio = meio
        self.tipo_id = tipo_id
        self.diametro = diametro  # nominal, em metros
        self.raio = raio          # raio de curvatura, em metros
        self.medida = medida      # altura (forro, parede) ou profundidade (piso); None = automática
        self.rota = None
        self.erro = None
        self.avisos = []


# Geometria 3D --------------------------------------------------------------

def _dist(a, b):
    return math.sqrt(sum((q - p) ** 2 for p, q in zip(a, b)))


def _escalar(a, b):
    return sum(p * q for p, q in zip(a, b))


def _direcao(a, b):
    d = _dist(a, b)
    return tuple((q - p) / d for p, q in zip(a, b))


def _angulo(u, v):
    return math.degrees(math.acos(max(-1.0, min(1.0, _escalar(u, v)))))


def simplificar(pontos):
    """Tira pontos repetidos e os que ficam no meio de um trecho reto."""
    limpos = []
    for p in pontos:
        if not limpos or _dist(limpos[-1], p) > 1e-3:
            limpos.append(p)
    k = 1
    while k < len(limpos) - 1:
        if _angulo(_direcao(limpos[k - 1], limpos[k]), _direcao(limpos[k], limpos[k + 1])) < ANGULO_RETO:
            del limpos[k]
        else:
            k += 1
    return limpos


def tracado_valido(pontos, raio):
    """As curvas passam de 90 graus? Cada trecho tem espaço para as curvas das pontas?"""
    if len(pontos) < 2:
        return False
    recuo = [0.0]  # quanto cada curva consome dos trechos vizinhos
    for k in range(1, len(pontos) - 1):
        ang = _angulo(_direcao(pontos[k - 1], pontos[k]), _direcao(pontos[k], pontos[k + 1]))
        if ang > ANGULO_MAXIMO:
            return False
        recuo.append(raio * math.tan(math.radians(ang) / 2.0))
    recuo.append(0.0)
    for k in range(len(pontos) - 1):
        if _dist(pontos[k], pontos[k + 1]) < recuo[k] + recuo[k + 1] + SOBRA_RETA:
            return False
    return True


# Traçado -------------------------------------------------------------------

def _saidas(el, outro, usados, inventar=False):
    """Conectores disponíveis. Sem nenhum (ou se pedido), inventa saídas na posição do ponto."""
    reais = [c for c in el.conectores
             if c.superficie or (c.livre and c.chave not in usados)]
    if reais and not inventar:
        return reais
    dx, dy = outro.pos[0] - el.pos[0], outro.pos[1] - el.pos[1]
    saidas = [Conector(None, el.pos, (0, 0, 1)), Conector(None, el.pos, (0, 0, -1))]
    if math.hypot(dx, dy) > 1e-3:
        saidas.append(Conector(None, el.pos, (dx, dy, 0)))
    return saidas


def _perna(c, cota, raio):
    """Do conector até a cota do trecho horizontal. None se não der para chegar."""
    x, y, z = c.pos
    minimo = raio + SOBRA_RETA
    if abs(c.direcao[2]) > 0.95:
        sobe = 1.0 if c.direcao[2] > 0 else -1.0
        if sobe * (cota - z) < minimo:
            return None
        return [c.pos, (x, y, cota)]
    if abs(c.direcao[2]) > 0.05:
        return None  # conector inclinado
    s = max(SAIDA_MINIMA, 2 * raio + SOBRA_RETA)
    fim = (x + c.direcao[0] * s, y + c.direcao[1] * s, z)
    if abs(cota - z) < 2 * raio + SOBRA_RETA:
        if abs(cota - z) > 0.15:
            return None
        return [c.pos, fim]  # quase na mesma cota: segue na altura do conector
    return [c.pos, fim, (fim[0], fim[1], cota)]


def _direto(ca, cb):
    """Um conector olha exatamente para o outro?"""
    if _dist(ca.pos, cb.pos) < 0.05:
        return False
    u = _direcao(ca.pos, cb.pos)
    return (_angulo(ca.direcao, u) < ANGULO_RETO and
            _angulo(cb.direcao, tuple(-v for v in u)) < ANGULO_RETO)


def _pelo_fundo(el, c):
    """O conector aponta para trás da parede? (o Y local da família aponta para o ambiente)"""
    if el.tipo not in m.TIPOS_PAREDE:
        return False
    dentro = (-math.sin(el.rotacao), math.cos(el.rotacao), 0.0)
    return _escalar(c.direcao, dentro) < -0.9


def _cota_aceita(z, cota, meio):
    baixo, cima = DESVIO_COTA[meio]
    return cota is None or cota - baixo <= z <= cota + cima


def _cotas_possiveis(cota, conectores, raio, meio):
    """A cota pedida e as alturas próximas em que algum conector encaixa melhor."""
    opcoes = set()
    if cota is not None:
        opcoes.add(cota)
    for c in conectores:
        if abs(c.direcao[2]) < 0.05:
            z = c.pos[2]
        else:
            z = c.pos[2] + (1 if c.direcao[2] > 0 else -1) * (raio + SOBRA_RETA + 0.03)
        if _cota_aceita(z, cota, meio):
            opcoes.add(z)
    return opcoes


def tracar(a, b, cota, raio, usados=(), meio="forro", inventar=(False, False)):
    """Melhor rota entre os elementos a e b, ou None.

    cota: z do trecho horizontal (None = livre, usado na parede).
    usados: chaves de conectores já ocupados por outras ligações da janela.
    inventar: em cada ponta, ignorar os conectores e terminar na posição do ponto.
    """
    saidas_a = _saidas(a, b, usados, inventar[0])
    saidas_b = _saidas(b, a, usados, inventar[1])
    melhor = None

    def avaliar(pontos, ca, cb, z):
        pontos = simplificar(pontos)
        if not tracado_valido(pontos, raio):
            return melhor
        horizontais = [(math.hypot(q[0] - p[0], q[1] - p[1]), (p[2] + q[2]) / 2.0)
                       for p, q in zip(pontos, pontos[1:])]
        maior = max(horizontais)
        r = Rota(pontos, ca, cb, maior[1] if maior[0] > 0.01 else z)
        if maior[0] > 0.01 and not _cota_aceita(r.cota, cota, meio):
            return melhor  # o trecho principal passaria pelo meio do ambiente
        custo = r.comprimento + CUSTO_CURVA * r.curvas
        if cota is not None:
            custo += 3.0 * abs(r.cota - cota)
        for p, q in zip(pontos, pontos[1:]):  # evita trechos inclinados
            if math.hypot(q[0] - p[0], q[1] - p[1]) > 0.01:
                custo += 5.0 * abs(q[2] - p[2])
        custo += CUSTO_FUNDO * (_pelo_fundo(a, ca) + _pelo_fundo(b, cb))
        if melhor is None or custo < melhor[0] - 1e-9:
            return custo, r
        return melhor

    for ca in saidas_a:
        for cb in saidas_b:
            if _direto(ca, cb):
                z = (ca.pos[2] + cb.pos[2]) / 2.0
                horizontal = abs(ca.direcao[2]) < 0.05
                # Na vertical (um acima do outro), só pela parede.
                if _cota_aceita(z, cota, meio) if horizontal else meio == "parede":
                    melhor = avaliar([ca.pos, cb.pos], ca, cb, z)
            for z in sorted(_cotas_possiveis(cota, (ca, cb), raio, meio)):
                pa = _perna(ca, z, raio)
                pb = _perna(cb, z, raio)
                if pa and pb:
                    melhor = avaliar(pa + pb[::-1], ca, cb, z)
    return melhor[1] if melhor else None


def na_mesma_parede(a, b):
    """Os dois elementos estão na mesma linha de parede?"""
    d = math.hypot(b.pos[0] - a.pos[0], b.pos[1] - a.pos[1])
    if d < MESMA_PAREDE:
        return True  # um acima do outro
    for el, outro in ((a, b), (b, a)):
        if el.ambiente is None:
            continue
        r = m.segmento_mais_proximo(el.ambiente, el.pos[:2])
        if r is None:
            continue
        _, p, q, _ = r
        c = m.distancia(p, q)
        nx, ny = -(q[1] - p[1]) / c, (q[0] - p[0]) / c
        fora = abs((outro.pos[0] - el.pos[0]) * nx + (outro.pos[1] - el.pos[1]) * ny)
        if fora <= MESMA_PAREDE:
            return True
    return False


def aberturas_no_caminho(rota, aberturas, piso):
    """Portas e janelas que o conduíte atravessa. piso: z do nível do pavimento."""
    achadas = []
    for p, q in zip(rota.pontos, rota.pontos[1:]):
        n = max(1, int(math.ceil(_dist(p, q) / 0.05)))
        for k in range(n + 1):
            f = k / float(n)
            x, y, z = [u + (v - u) * f for u, v in zip(p, q)]
            for ab in aberturas:
                if ab in achadas:
                    continue
                base = ab.cota if ab.cota is not None else piso
                if not (base + ab.peitoril < z < base + ab.peitoril + ab.altura):
                    continue
                wx, wy = x - ab.centro[0], y - ab.centro[1]
                ao_longo = abs(wx * ab.direcao[0] + wy * ab.direcao[1])
                fora = abs(-wx * ab.direcao[1] + wy * ab.direcao[0])
                if ao_longo < ab.largura / 2.0 and fora < m.TOLERANCIA_ABERTURA:
                    achadas.append(ab)
    return achadas


def cota_da_ligacao(lig, piso, forro, profundidade):
    """z do trecho horizontal: o que o usuário digitou ou o padrão do meio."""
    if lig.meio == "piso":
        return piso - (lig.medida if lig.medida is not None else profundidade)
    if lig.medida is not None:
        return piso + lig.medida
    if lig.meio == "forro":
        tetos = [e.pos[2] for e in (lig.a, lig.b) if e.tipo == "lum_teto"]
        return max(tetos) if tetos else forro
    return None


def recalcular(ligacoes, piso, forro, profundidade, aberturas=()):
    """Refaz todas as rotas, na ordem, sem repetir conector."""
    usados = set()
    for lig in ligacoes:
        lig.rota = None
        lig.erro = None
        lig.avisos = []
        if lig.meio == "piso" and "lum_teto" in (lig.a.tipo, lig.b.tipo):
            lig.erro = u"Luminária de teto não desce até o piso. Use o forro."
            continue
        if lig.meio == "parede":
            if "lum_teto" in (lig.a.tipo, lig.b.tipo):
                lig.erro = u"Luminária de teto não fica na parede. Use o forro."
                continue
            if not na_mesma_parede(lig.a, lig.b):
                lig.erro = u"Os dois elementos não estão na mesma parede. Use o forro ou o piso."
                continue
        cota = cota_da_ligacao(lig, piso, forro, profundidade)
        rota = None
        for inventar in ((False, False), (True, False), (False, True), (True, True)):
            rota = tracar(lig.a, lig.b, cota, lig.raio, usados, lig.meio, inventar)
            if rota is not None:
                break
        if rota is None:
            lig.erro = u"Não achei um caminho com curvas de até 90 graus. Mude a altura, o meio ou o diâmetro."
            continue
        lig.rota = rota
        for el, c in ((lig.a, rota.inicio), (lig.b, rota.fim)):
            if c.chave is not None and not c.superficie:
                usados.add(c.chave)
            elif c.superficie:
                lig.avisos.append(u"{0}: o conduíte chega à face, sem conexão.".format(el.nome))
            elif el.conectores:
                lig.avisos.append(u"{0}: nenhum conector livre serve para este caminho; termina no ponto, sem conexão.".format(el.nome))
            else:
                lig.avisos.append(u"{0}: família sem conector; termina no ponto, sem conexão.".format(el.nome))
        # Poucos centímetros de ajuste são normais; avisa se for mais, ou se o valor foi digitado.
        if cota is not None and abs(rota.cota - cota) > (0.10 if lig.medida is None else 0.01):
            lig.avisos.append(u"Trecho horizontal ajustado à altura do conector.")
        for ab in aberturas_no_caminho(rota, aberturas, piso):
            lig.avisos.append(u"Atravessa {0}.".format(ab.nome or ab.tipo))


def polegadas(texto):
    """'3/4' -> 0,01905 m; '1 1/4' -> 0,03175 m."""
    total = 0.0
    for parte in str(texto).replace('"', "").split():
        if "/" in parte:
            n, d = parte.split("/")
            total += float(n) / float(d)
        else:
            total += float(parte)
    return total * 0.0254
