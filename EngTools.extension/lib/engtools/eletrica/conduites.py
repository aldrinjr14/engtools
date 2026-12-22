# -*- coding: utf-8 -*-
"""Traçado dos conduítes entre dois elementos, sem depender do Revit.

Tudo em METROS; aqui o z é absoluto (cota do projeto, não a altura do piso).

Ideia: cada elemento tem conectores (posição + direção de saída). O traçado sai
de um conector, chega à cota do trecho horizontal, vai em linha reta até o
outro elemento e entra num conector dele. Pela parede, o trecho horizontal segue
o contorno dos ambientes e vira nos cantos. Todas as combinações de conectores
são testadas e vence a de menor custo (comprimento + curvas + desvios).
"""
import heapq
import math

from engtools.eletrica import modelo as m

MEIOS = ("forro", "piso", "parede")
NOMES_MEIO = {"forro": u"Pelo forro", "piso": u"Pelo piso", "parede": u"Pela parede"}

SAIDA_MINIMA = 0.20       # trecho reto ao sair de um conector lateral, antes da curva (m)
SOBRA_RETA = 0.02         # sobra de tubo reto além das curvas, em cada trecho (m)
# Quanto a cota pode se ajustar à altura dos conectores: (para baixo, para cima), em m.
# Pelo piso só pode descer mais; pelo forro, quase só subir. Nunca fica no meio do ambiente.
DESVIO_COTA = {"forro": (0.10, 0.40), "piso": (0.40, 0.02), "parede": (0.02, 0.02)}
PERTO_DA_PAREDE = 0.30    # afastamento máximo entre o elemento e o contorno (m)
JUNTAR = 0.02             # vértices a menos disso são o mesmo canto (m)
CUSTO_ABERTURA = 20.0     # atravessar porta ou janela só se não houver outro jeito
DENTRO_DA_PAREDE = 0.15   # na vista por parede, mostra o conduíte até esta distância dela (m)
ACIMA_DA_ABERTURA = 0.10  # folga ao passar por cima de porta ou janela (m)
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

    def __init__(self, a, b, meio, tipo_id=None, diametro=None, raio=0.12, medida=None, so90=False):
        self.a = a
        self.b = b
        self.meio = meio
        self.tipo_id = tipo_id
        self.diametro = diametro  # nominal, em metros
        self.raio = raio          # raio de curvatura, em metros
        self.medida = medida      # altura (forro, parede) ou profundidade (piso); None = automática
        self.so90 = so90          # eletroduto rígido: só curvas de 90 graus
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


def tracado_valido(pontos, raio, so90=False):
    """As curvas são possíveis? Cada trecho tem espaço para as curvas das pontas?"""
    if len(pontos) < 2:
        return False
    recuo = [0.0]  # quanto cada curva consome dos trechos vizinhos
    for k in range(1, len(pontos) - 1):
        ang = _angulo(_direcao(pontos[k - 1], pontos[k]), _direcao(pontos[k], pontos[k + 1]))
        if ang > ANGULO_MAXIMO or (so90 and ang < 89.5):
            return False
        recuo.append(raio * math.tan(math.radians(ang) / 2.0))
    recuo.append(0.0)
    for k in range(len(pontos) - 1):
        if _dist(pontos[k], pontos[k + 1]) < recuo[k] + recuo[k + 1] + SOBRA_RETA:
            return False
    return True


# Paredes -------------------------------------------------------------------

class Paredes(object):
    """Rede formada pelos contornos dos ambientes de um pavimento.

    Contornos que se encostam (linhas separadoras em comum) ficam ligados, e o
    conduíte pode passar de um ambiente para outro. Se houver uma folga entre
    eles (espessura da parede), cada ambiente é uma rede separada.
    """

    def __init__(self, ambientes, aberturas=(), piso=0.0):
        self.aberturas = aberturas
        self.piso = piso
        self.nos = []
        self.trechos = []  # [(i, j)] índices dos nós
        self._memoria = {}
        segmentos = [(a, b) for amb in ambientes for a, b, _ in amb.segmentos()]
        pares = [(self._no(a), self._no(b)) for a, b in segmentos]
        vistos = set()
        for i, j in pares:
            # Divide o segmento nos cantos de outros ambientes que caem nele.
            a, b = self.nos[i], self.nos[j]
            meio = []
            for k, p in enumerate(self.nos):
                if k in (i, j):
                    continue
                _, t, d = m.projetar_no_segmento(p, a, b)
                if d <= JUNTAR and 0.0 < t < 1.0:
                    meio.append((t, k))
            seq = [i] + [k for _, k in sorted(meio)] + [j]
            for u, v in zip(seq, seq[1:]):
                chave = (min(u, v), max(u, v))
                if u != v and chave not in vistos:
                    vistos.add(chave)
                    self.trechos.append(chave)

    def _no(self, p):
        for k, q in enumerate(self.nos):
            if m.distancia(p, q) <= JUNTAR:
                return k
        self.nos.append(p)
        return len(self.nos) - 1

    def aberturas_na_altura(self, a, b, z):
        """Portas e janelas do trecho ab que ocupam a cota z."""
        saida = []
        for d0, d1, ab in m.aberturas_no_segmento(a, b, self.aberturas):
            base = ab.cota if ab.cota is not None else self.piso
            if base + ab.peitoril < z < base + ab.peitoril + ab.altura:
                saida.append(ab)
        return saida

    def _encaixar(self, p):
        """Trecho mais próximo do ponto: (projeção, (i, j)) ou None."""
        melhor = None
        for i, j in self.trechos:
            q, _, d = m.projetar_no_segmento(p, self.nos[i], self.nos[j])
            if d <= PERTO_DA_PAREDE and (melhor is None or d < melhor[0]):
                melhor = (d, q, (i, j))
        return melhor[1:] if melhor else None

    def caminhos(self, a, b, z):
        """Até dois caminhos pela parede (um para cada lado): [(pontos 2D, custo extra)]."""
        chave = (a, b, round(z, 4))
        if chave not in self._memoria:
            self._memoria[chave] = self._caminhos(a, b, z)
        return self._memoria[chave]

    def _caminhos(self, a, b, z):
        ea, eb = self._encaixar(a), self._encaixar(b)
        if ea is None or eb is None:
            return []
        pos = dict(enumerate(self.nos))
        pos["a"], pos["b"] = ea[0], eb[0]
        arestas = [t for t in self.trechos if t != ea[1] and t != eb[1]]
        if ea[1] == eb[1]:
            i, j = ea[1]
            if m.distancia(self.nos[i], pos["a"]) > m.distancia(self.nos[i], pos["b"]):
                i, j = j, i
            arestas += [(i, "a"), ("a", "b"), ("b", j)]
        else:
            arestas += [(ea[1][0], "a"), ("a", ea[1][1]), (eb[1][0], "b"), ("b", eb[1][1])]
        vizinhos = {}
        for u, v in arestas:
            comp = m.distancia(pos[u], pos[v])
            extra = CUSTO_ABERTURA * len(self.aberturas_na_altura(pos[u], pos[v], z)) if comp > 1e-6 else 0.0
            vizinhos.setdefault(u, []).append((v, comp, extra))
            vizinhos.setdefault(v, []).append((u, comp, extra))
        saida = []
        evitar = set()
        for _ in range(2):
            r = self._menor(vizinhos, evitar)
            if r is None:
                break
            nos, extra = r
            pts = simplificar([(pos[n][0], pos[n][1], 0.0) for n in nos])
            if [(p[0], p[1]) for p in pts] not in [c for c, _ in saida]:
                saida.append(([(p[0], p[1]) for p in pts], extra))
            evitar = set(frozenset(par) for par in zip(nos, nos[1:]))
        return saida

    @staticmethod
    def _menor(vizinhos, evitar):
        """Caminho de menor custo de 'a' até 'b' (Dijkstra), fugindo dos trechos em `evitar`."""
        fila = [(0.0, 0, "a", ["a"], 0.0)]
        feitos = set()
        ordem = 0  # desempata a fila sem comparar nomes de nós
        while fila:
            custo, _, no, caminho, extra = heapq.heappop(fila)
            if no == "b":
                return caminho, extra
            if no in feitos:
                continue
            feitos.add(no)
            for v, comp, ex in vizinhos.get(no, []):
                if v in feitos:
                    continue
                ordem += 1
                desvio = 100.0 if frozenset((no, v)) in evitar else 0.0
                heapq.heappush(fila, (custo + comp + ex + desvio, ordem, v, caminho + [v], extra + ex))
        return None


def _cantos(inicio, fim, caminho):
    """Cantos do caminho, deslocados para alinhar com os conectores dentro da parede.

    inicio, fim: posições (x, y) de onde o conduíte entra e sai do caminho.
    """
    n = len(caminho) - 1
    if n < 2:
        return []
    dirs = [_direcao(caminho[k], caminho[k + 1]) for k in range(n)]

    def afastamento(p, k):  # distância com sinal até a linha do trecho k
        q = caminho[k]
        return -(p[0] - q[0]) * dirs[k][1] + (p[1] - q[1]) * dirs[k][0]

    desvio = [afastamento(inicio, 0)] * (n - 1) + [afastamento(fim, n - 1)]
    cantos = []
    for k in range(1, n):
        u, v = dirs[k - 1], dirs[k]
        p = (caminho[k][0] - u[1] * desvio[k - 1], caminho[k][1] + u[0] * desvio[k - 1])
        q = (caminho[k][0] - v[1] * desvio[k], caminho[k][1] + v[0] * desvio[k])
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 0.05:
            cantos.append(caminho[k])  # quase alinhados: usa o próprio canto
            continue
        t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
        cantos.append((p[0] + u[0] * t, p[1] + u[1] * t))
    return cantos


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


def _em_esquadro(p, q, eixo):
    """Trechos do meio só com ângulos retos, nas direções do eixo: listas de cantos (x, y)."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    u = (eixo[0], eixo[1])
    v = (-u[1], u[0])
    a = dx * u[0] + dy * u[1]
    b = dx * v[0] + dy * v[1]

    def em(ca, cb):
        return (p[0] + u[0] * ca + v[0] * cb, p[1] + u[1] * ca + v[1] * cb)

    if abs(a) < 1e-3 or abs(b) < 1e-3:
        return [[]]
    return [[em(a, 0)], [em(0, b)], [em(a / 2, 0), em(a / 2, b)], [em(0, b / 2), em(a, b / 2)]]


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


def _ao_longo(con, p, q):
    """Conector vertical ou paralelo à parede pq (os que apontam para fora dela não servem)."""
    if abs(con.direcao[2]) > 0.95:
        return True
    u = _direcao(p, q)
    return abs(con.direcao[0] * u[0] + con.direcao[1] * u[1]) > 0.999


def _eixos(a, b, ca, cb):
    """Direções para o traçado em esquadro: as dos conectores laterais ou a das paredes."""
    eixos = [c.direcao for c in (ca, cb) if abs(c.direcao[2]) < 0.05 and c.chave is not None]
    if eixos:
        return eixos
    for el in (a, b):
        r = m.segmento_mais_proximo(el.ambiente, el.pos[:2]) if el.ambiente else None
        if r is not None:
            return [_direcao(r[1], r[2])]
    return [(1.0, 0.0)]


def _cotas_sobre_aberturas(a, b, cotas, paredes, teto):
    """Alturas logo acima das portas e janelas que o caminho pela parede encontraria."""
    saida = set()
    for z in cotas:
        for caminho, extra in paredes.caminhos(a.pos[:2], b.pos[:2], z):
            if not extra:
                continue
            for p, q in zip(caminho, caminho[1:]):
                for ab in paredes.aberturas_na_altura(p, q, z):
                    base = ab.cota if ab.cota is not None else paredes.piso
                    acima = base + ab.peitoril + ab.altura + ACIMA_DA_ABERTURA
                    if teto is None or acima < teto:
                        saida.add(acima)
    return saida


def tracar(a, b, cota, raio, usados=(), meio="forro", inventar=(False, False),
           so90=False, paredes=None, teto=None):
    """Melhor rota entre os elementos a e b, ou None.

    cota: z do trecho horizontal (None = livre, usado na parede).
    usados: chaves de conectores já ocupados por outras ligações da janela.
    inventar: em cada ponta, ignorar os conectores e terminar na posição do ponto.
    so90: só curvas de 90 graus (eletroduto rígido); o trecho horizontal vai em esquadro.
    paredes: rede de paredes do pavimento, obrigatória se meio for "parede".
    teto: cota máxima ao passar por cima de portas e janelas.
    """
    saidas_a = _saidas(a, b, usados, inventar[0])
    saidas_b = _saidas(b, a, usados, inventar[1])
    melhor = None

    def avaliar(pontos, ca, cb, z, extra=0.0):
        pontos = simplificar(pontos)
        if not tracado_valido(pontos, raio, so90):
            return melhor
        horizontais = [(math.hypot(q[0] - p[0], q[1] - p[1]), (p[2] + q[2]) / 2.0)
                       for p, q in zip(pontos, pontos[1:])]
        maior = max(horizontais)
        r = Rota(pontos, ca, cb, maior[1] if maior[0] > 0.01 else z)
        if maior[0] > 0.01 and not _cota_aceita(r.cota, cota, meio):
            return melhor  # o trecho principal passaria pelo meio do ambiente
        custo = r.comprimento + CUSTO_CURVA * r.curvas + extra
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
                if meio == "parede" and horizontal:
                    # Direto só se o caminho entre eles for um trecho reto da mesma parede.
                    for caminho, extra in paredes.caminhos(a.pos[:2], b.pos[:2], z):
                        if len(caminho) == 2 and _cota_aceita(z, cota, meio):
                            melhor = avaliar([ca.pos, cb.pos], ca, cb, z, extra)
                elif meio == "parede" or (horizontal and _cota_aceita(z, cota, meio)):
                    melhor = avaliar([ca.pos, cb.pos], ca, cb, z)
            cotas = _cotas_possiveis(cota, (ca, cb), raio, meio)
            if meio == "parede" and cota is None:
                cotas |= _cotas_sobre_aberturas(a, b, cotas, paredes, teto)
            for z in sorted(cotas):
                pa = _perna(ca, z, raio)
                pb = _perna(cb, z, raio)
                if not pa or not pb:
                    continue
                p, q = pa[-1], pb[-1]
                if meio == "parede":
                    for caminho, extra in paredes.caminhos(a.pos[:2], b.pos[:2], z):
                        if len(caminho) > 1 and not (_ao_longo(ca, caminho[0], caminho[1]) and
                                                     _ao_longo(cb, caminho[-1], caminho[-2])):
                            continue
                        cantos = [(x, y, z) for x, y in _cantos(p[:2], q[:2], caminho)]
                        melhor = avaliar(pa + cantos + pb[::-1], ca, cb, z, extra)
                elif so90:
                    for eixo in _eixos(a, b, ca, cb):
                        for cantos in _em_esquadro(p, q, eixo):
                            meio_do_caminho = [(x, y, p[2]) for x, y in cantos]
                            melhor = avaliar(pa + meio_do_caminho + pb[::-1], ca, cb, z)
                else:
                    melhor = avaliar(pa + pb[::-1], ca, cb, z)
    return melhor[1] if melhor else None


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


def na_vista(pontos, vista, piso):
    """Partes do conduíte que correm na parede da vista (modelo.VistaParede).

    Retorna [((s0, h0), (s1, h1))]: s = posição horizontal na vista, h = altura
    acima do piso. Um conduíte que só atravessa a parede vira um trecho quase nulo.
    """
    trechos = []
    for p, q in zip(pontos, pontos[1:]):
        t0, t1 = 0.0, 1.0
        fora = [(x[0] - vista.a[0]) * vista.normal[0] + (x[1] - vista.a[1]) * vista.normal[1] for x in (p, q)]
        s = [vista.s_de(p), vista.s_de(q)]
        for (v0, v1), minimo, maximo in ((fora, -DENTRO_DA_PAREDE, DENTRO_DA_PAREDE),
                                         (s, -0.01, vista.comp + 0.01)):
            if abs(v1 - v0) < 1e-9:
                if not minimo <= v0 <= maximo:
                    t1 = -1.0
                continue
            a, b = sorted(((minimo - v0) / (v1 - v0), (maximo - v0) / (v1 - v0)))
            t0, t1 = max(t0, a), min(t1, b)
        if t1 < t0:
            continue
        trechos.append(tuple((s[0] + (s[1] - s[0]) * t, p[2] + (q[2] - p[2]) * t - piso) for t in (t0, t1)))
    return trechos


def elemento_na_vista(el, vista):
    """O elemento está nesta parede?"""
    if el.tipo == "lum_teto" or (el.ambiente is not None and el.ambiente.id != vista.ambiente.id):
        return False
    _, _, d = m.projetar_no_segmento(el.pos[:2], vista.a, vista.b)
    if d > PERTO_DA_PAREDE:
        return False
    r = m.segmento_mais_proximo(vista.ambiente, el.pos[:2])
    return r[1] == vista.a and r[2] == vista.b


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


def recalcular(ligacoes, piso, forro, profundidade, aberturas=(), paredes=None):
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
            if paredes is None or not paredes.caminhos(lig.a.pos[:2], lig.b.pos[:2], piso):
                lig.erro = u"Não há parede contínua entre os dois elementos. Use o forro ou o piso."
                continue
        cota = cota_da_ligacao(lig, piso, forro, profundidade)
        rota = None
        for inventar in ((False, False), (True, False), (False, True), (True, True)):
            rota = tracar(lig.a, lig.b, cota, lig.raio, usados, lig.meio, inventar,
                          lig.so90, paredes, forro)
            if rota is not None:
                break
        if rota is None:
            lig.erro = (u"Não achei um caminho {0}. Mude a altura, o caminho, o diâmetro ou o tipo.".format(
                u"só com curvas de 90 graus" if lig.so90 else u"com curvas de até 90 graus"))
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


def parece_rigido(nome):
    """Palpite pelo nome do tipo: rígidos usam peças de 90 graus. O usuário pode trocar."""
    n = m.normalizar(nome)
    if u"flex" in n or u"corrug" in n:
        return False
    return any(t in n for t in (u"rigid", u"condulete", u"galvaniz", u"aco", u"metal"))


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
