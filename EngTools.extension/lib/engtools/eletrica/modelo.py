# -*- coding: utf-8 -*-
"""Dados e geometria da ferramenta Elétrica, sem nenhuma dependência do Revit.

Tudo aqui está em METROS e em coordenadas de planta (x, y).
Por não depender do Revit, este arquivo é testado automaticamente fora dele
(pasta tests/ do repositório) e pode ser traduzido quase 1:1 para C# na fase 2.
"""
import math

# Tipos de ponto ------------------------------------------------------------

TIPOS = ("tomada", "logica", "lum_teto", "lum_parede")
NOMES_TIPO = {
    "tomada": u"Tomada",
    "logica": u"Lógica",
    "lum_teto": u"Luminária de teto",
    "lum_parede": u"Luminária de parede",
}
# Pontos que ficam na parede (grudam no contorno do ambiente).
TIPOS_PAREDE = ("tomada", "logica", "lum_parede")
# Altura padrão ao inserir cada tipo de parede (chave de alturas_parede no JSON).
ALTURA_PADRAO_TIPO = {"tomada": "baixo", "logica": "baixo", "lum_parede": "alto"}


class Ponto(object):
    """Um ponto elétrico ainda não modelado (só existe na pré-visualização)."""

    def __init__(self, tipo, x, y, altura, ambiente_id, simbolo_id=None, nivel_id=None, rotacao=0.0):
        self.tipo = tipo
        self.x = x                  # metros, coordenada de projeto do Revit
        self.y = y
        self.altura = altura        # metros acima do nível
        self.ambiente_id = ambiente_id
        self.simbolo_id = simbolo_id  # id do tipo de família escolhido
        self.nivel_id = nivel_id    # nível onde será inserido
        self.rotacao = rotacao      # radianos, giro em torno do eixo Z
        self.elemento_id = None     # id do elemento no Revit (None = ponto novo)
        self.original = None        # estado ao ser lido do modelo (para saber se mudou)
        self.sugestao = None        # estado ao ser sugerido pelo modo NBR 5410

    @property
    def de_parede(self):
        return self.tipo in TIPOS_PAREDE

    @property
    def existente(self):
        return self.elemento_id is not None

    def estado(self):
        return (round(self.x, 4), round(self.y, 4), round(self.altura, 4),
                round(self.rotacao, 4), self.simbolo_id, self.nivel_id)

    def marcar_original(self):
        self.original = self.estado()

    @property
    def alterado(self):
        """Ponto existente que foi mexido na pré-visualização."""
        return self.existente and self.estado() != self.original

    def marcar_sugestao(self):
        self.sugestao = self.estado()

    @property
    def sugestao_intacta(self):
        """Ponto novo criado pelo modo NBR 5410 em que o usuário não mexeu."""
        return not self.existente and self.sugestao is not None and self.estado() == self.sugestao


class Abertura(object):
    """Porta ou janela, lida do modelo ou de um vínculo.

    centro: ponto de inserção (x, y), no eixo da parede. direcao: vetor ao longo
    da parede. largura, peitoril e altura em metros (peitoril acima do piso).
    """

    def __init__(self, tipo, centro, direcao, largura, peitoril, altura, nome=u"", cota=None):
        self.cota = cota  # z do nível da abertura em metros (None = não informado)
        self.tipo = tipo  # "porta" ou "janela"
        self.centro = centro
        c = math.hypot(direcao[0], direcao[1]) or 1.0
        self.direcao = (direcao[0] / c, direcao[1] / c)
        self.largura = largura
        self.peitoril = peitoril
        self.altura = altura
        self.nome = nome


class Ambiente(object):
    """Um ambiente (Room) lido do Revit.

    loops: lista de contornos; cada contorno é uma lista de (x, y) em metros,
    fechado implicitamente (o último ponto liga no primeiro).
    """

    def __init__(self, id, nome, numero, nivel_id, nivel_nome, loops, altura=None):
        self.id = id
        self.altura = altura  # pé-direito em metros (None se o Revit não informar)
        self.nome = nome
        self.numero = numero
        self.nivel_id = nivel_id
        self.nivel_nome = nivel_nome
        self.loops = loops
        self.tipo_area = None  # tipo da NBR 5410 (chaves em nbr5410.TIPOS_AMBIENTE)

    def rotulo(self):
        base = u"{0} {1}".format(self.numero or u"", self.nome or u"").strip()
        return base or u"(sem nome)"

    def indice_loop_externo(self):
        """O contorno externo é o de maior área (os outros são furos, ex.: pilares)."""
        areas = [abs(area_assinada(l)) for l in self.loops]
        return areas.index(max(areas)) if areas else 0

    def segmentos(self):
        """Lista de (a, b, loop) com os segmentos de todos os contornos."""
        saida = []
        for i, loop in enumerate(self.loops):
            n = len(loop)
            for k in range(n):
                a = loop[k]
                b = loop[(k + 1) % n]
                if distancia(a, b) > 1e-6:
                    saida.append((a, b, i))
        return saida

    def limites(self):
        """(xmin, ymin, xmax, ymax) de todos os contornos."""
        xs = [p[0] for l in self.loops for p in l]
        ys = [p[1] for l in self.loops for p in l]
        return (min(xs), min(ys), max(xs), max(ys))


# Geometria -----------------------------------------------------------------

def distancia(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def area_assinada(pts):
    """Área com sinal: positiva se o contorno é anti-horário."""
    s = 0.0
    n = len(pts)
    for k in range(n):
        x1, y1 = pts[k]
        x2, y2 = pts[(k + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def projetar_no_segmento(p, a, b):
    """Projeta p no segmento ab.

    Retorna (q, t, d): q = ponto projetado, t = posição de 0 (em a) a 1 (em b),
    d = distância de p até q.
    """
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    comp2 = dx * dx + dy * dy
    if comp2 == 0:
        return a, 0.0, distancia(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / comp2
    t = max(0.0, min(1.0, t))
    q = (a[0] + t * dx, a[1] + t * dy)
    return q, t, distancia(p, q)


def segmento_mais_proximo(ambiente, p):
    """Segmento do contorno mais próximo de p.

    Retorna (q, a, b, loop) ou None se o ambiente não tiver contorno.
    """
    melhor = None
    for a, b, loop in ambiente.segmentos():
        q, t, d = projetar_no_segmento(p, a, b)
        if melhor is None or d < melhor[0]:
            melhor = (d, q, a, b, loop)
    if melhor is None:
        return None
    return melhor[1], melhor[2], melhor[3], melhor[4]


def normal_interna(ambiente, a, b, loop):
    """Vetor unitário perpendicular ao segmento ab, apontando para DENTRO do ambiente.

    No contorno externo o interior fica dentro do polígono; nos furos, fora dele.
    A regra: num contorno anti-horário o interior do polígono fica à esquerda.
    """
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    comp = math.hypot(dx, dy)
    esquerda = (-dy / comp, dx / comp)
    anti_horario = area_assinada(ambiente.loops[loop]) > 0
    externo = loop == ambiente.indice_loop_externo()
    # Interior à esquerda: externo anti-horário, ou furo horário.
    if anti_horario == externo:
        return esquerda
    return (-esquerda[0], -esquerda[1])


def rotacao_para_dentro(normal, ajuste_graus=0.0):
    """Ângulo (radianos) que gira a família para o eixo Y local apontar na direção `normal`.

    `ajuste_graus` corrige famílias que "olham" para outro eixo (configurável no JSON).
    """
    return math.atan2(normal[1], normal[0]) - math.pi / 2.0 + math.radians(ajuste_graus)


def encaixar_na_parede(ambiente, p, ajuste_graus=0.0):
    """Leva p para o contorno mais próximo.

    Retorna (q, rotacao, info) ou None. info = (a, b, dist_inicio, dist_fim).
    """
    r = segmento_mais_proximo(ambiente, p)
    if r is None:
        return None
    q, a, b, loop = r
    n = normal_interna(ambiente, a, b, loop)
    info = (a, b, distancia(a, q), distancia(q, b))
    return q, rotacao_para_dentro(n, ajuste_graus), info


def ponto_no_poligono(p, pts):
    """Teste par-ímpar: p está dentro do polígono?"""
    x, y = p
    dentro = False
    n = len(pts)
    for k in range(n):
        x1, y1 = pts[k]
        x2, y2 = pts[(k + 1) % n]
        if (y1 > y) != (y2 > y):
            xc = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xc > x:
                dentro = not dentro
    return dentro


def distancia_ao_contorno(ambiente, p):
    r = segmento_mais_proximo(ambiente, p)
    return distancia(p, r[0]) if r is not None else float("inf")


def ambiente_contem(ambiente, p, tolerancia=0.05):
    """p está dentro do ambiente (ou no contorno, com tolerância)?"""
    if distancia_ao_contorno(ambiente, p) <= tolerancia:
        return True
    externo = ambiente.indice_loop_externo()
    if not ponto_no_poligono(p, ambiente.loops[externo]):
        return False
    for i, loop in enumerate(ambiente.loops):
        if i != externo and ponto_no_poligono(p, loop):
            return False  # dentro de um furo (ex.: pilar)
    return True


def ambiente_do_ponto(ambientes, p, elevacao_nivel, elevacoes):
    """Ambiente de um ponto existente.

    Entre os ambientes que contêm p em planta, prefere o de nível mais alto
    que não fique acima do nível do ponto (luminárias de teto ficam no nível
    do forro, acima do ambiente). elevacoes: nivel_id -> elevação (m).
    """
    melhor = None
    for a in ambientes:
        if not ambiente_contem(a, p):
            continue
        e = elevacoes.get(a.nivel_id)
        if e is None or e > elevacao_nivel + 1e-6:
            continue
        if melhor is None or e > melhor[0]:
            melhor = (e, a)
    return melhor[1] if melhor else None


# Cotas ---------------------------------------------------------------------

class Cota(object):
    """Uma cota da pré-visualização, que pode ser editada.

    ini, fim: extremos medidos (planta). valor: distância entre eles.
    Ao editar, `ponto` se move para `ancora + direcao * novo_valor`
    (o novo valor fica limitado a 0..maximo). `normal` diz para que lado
    a linha de cota é afastada no desenho (vetor unitário na planta).
    """

    def __init__(self, ini, fim, ponto, ancora, direcao, maximo, normal, afastar=True, eixo="h"):
        self.eixo = eixo  # "h" = posição ao longo; "v" = altura (vista por parede)
        self.ini = ini
        self.fim = fim
        self.ponto = ponto
        self.ancora = ancora
        self.direcao = direcao
        self.maximo = maximo
        self.normal = normal
        self.afastar = afastar

    @property
    def editavel(self):
        return self.ponto is not None

    @property
    def valor(self):
        return distancia(self.ini, self.fim)

    def nova_posicao(self, novo_valor):
        v = max(0.0, min(self.maximo, novo_valor))
        return (self.ancora[0] + self.direcao[0] * v, self.ancora[1] + self.direcao[1] * v)


def _unitario(a, b):
    c = distancia(a, b)
    return ((b[0] - a[0]) / c, (b[1] - a[1]) / c)


def cotas_em_cadeia(a, b, estacoes, normal):
    """Cota em cadeia de a até b passando pelas estações.

    estacoes: [(distancia_de_a, ponto_ou_None)]; None = referência fixa
    (ex.: borda de porta). Editar uma cota move o ponto do fim dela, a partir
    da estação anterior; se o fim for fixo, move o ponto do início, a partir do
    fim. Entre duas referências fixas a cota é só informativa.
    """
    comp = distancia(a, b)
    if comp < 1e-9:
        return []
    u = _unitario(a, b)
    est = [(0.0, None)] + sorted(estacoes, key=lambda e: e[0]) + [(comp, None)]

    def pos(d):
        return (a[0] + u[0] * d, a[1] + u[1] * d)

    cotas = []
    for k in range(len(est) - 1):
        d0, p0 = est[k]
        d1, p1 = est[k + 1]
        if p1 is not None:
            cotas.append(Cota(pos(d0), pos(d1), p1, pos(d0), u, comp - d0, normal))
        elif p0 is not None:
            cotas.append(Cota(pos(d0), pos(d1), p0, pos(d1), (-u[0], -u[1]), d1, normal))
        else:
            cotas.append(Cota(pos(d0), pos(d1), None, pos(d0), u, 0.0, normal))
    return cotas


def cotas_de_parede(ambiente, pontos):
    """Cotas em cadeia (planta) ao longo de cada parede que tem pontos.

    Para cada segmento do contorno: canto inicial -> ponto -> ponto -> canto final.
    """
    grupos = {}
    for p in pontos:
        if not p.de_parede:
            continue
        r = segmento_mais_proximo(ambiente, (p.x, p.y))
        if r is None:
            continue
        q, a, b, loop = r
        grupos.setdefault((a, b, loop), []).append((distancia(a, q), p))
    cotas = []
    for (a, b, loop), itens in grupos.items():
        cotas.extend(cotas_em_cadeia(a, b, itens, normal_interna(ambiente, a, b, loop)))
    return cotas


def raio_ate_contorno(ambiente, p, direcao):
    """Distância de p até o contorno, andando na `direcao` (unitária). None se não bater."""
    melhor = None
    for a, b, _ in ambiente.segmentos():
        ex = b[0] - a[0]
        ey = b[1] - a[1]
        den = direcao[0] * ey - direcao[1] * ex
        if abs(den) < 1e-12:
            continue
        wx = a[0] - p[0]
        wy = a[1] - p[1]
        t = (wx * ey - wy * ex) / den          # ao longo do raio
        s = (wx * direcao[1] - wy * direcao[0]) / den  # ao longo do segmento (0..1)
        if t > 1e-9 and -1e-9 <= s <= 1 + 1e-9:
            if melhor is None or t < melhor:
                melhor = t
    return melhor


def cotas_de_teto(ambiente, ponto):
    """Cotas de um ponto de teto até a parede mais próxima em X e em Y."""
    p = (ponto.x, ponto.y)
    cotas = []
    for eixo in ((1.0, 0.0), (0.0, 1.0)):
        menos = (-eixo[0], -eixo[1])
        d_mais = raio_ate_contorno(ambiente, p, eixo)
        d_menos = raio_ate_contorno(ambiente, p, menos)
        if d_mais is None or d_menos is None:
            continue
        if d_mais <= d_menos:
            ida, d = eixo, d_mais
        else:
            ida, d = menos, d_menos
        parede = (p[0] + ida[0] * d, p[1] + ida[1] * d)
        volta = (-ida[0], -ida[1])
        normal = (-eixo[1], eixo[0])
        cotas.append(Cota(parede, p, ponto, parede, volta, d_mais + d_menos, normal, afastar=False))
    return cotas


# Vista por parede ----------------------------------------------------------

TOLERANCIA_ABERTURA = 0.35  # distância máxima (m) do eixo da porta/janela até a face do ambiente


def aberturas_no_segmento(a, b, aberturas, tolerancia=TOLERANCIA_ABERTURA):
    """Portas e janelas que ficam no segmento ab.

    Retorna [(d_inicio, d_fim, abertura)], distâncias medidas a partir de a,
    já recortadas ao comprimento do segmento.
    """
    comp = distancia(a, b)
    if comp < 1e-9:
        return []
    u = _unitario(a, b)
    saida = []
    for ab in aberturas:
        if abs(ab.direcao[0] * u[0] + ab.direcao[1] * u[1]) < 0.9:
            continue  # não é paralela a esta parede
        wx = ab.centro[0] - a[0]
        wy = ab.centro[1] - a[1]
        ao_longo = wx * u[0] + wy * u[1]
        afastamento = abs(-wx * u[1] + wy * u[0])
        if afastamento > tolerancia:
            continue
        d0 = max(0.0, ao_longo - ab.largura / 2.0)
        d1 = min(comp, ao_longo + ab.largura / 2.0)
        if d1 - d0 > 1e-6:
            saida.append((d0, d1, ab))
    saida.sort(key=lambda f: f[0])
    return saida


def ponto_em_abertura(d, altura, faixas, folga=0.05):
    """A abertura onde o ponto (distância d ao longo da parede, altura) cai, ou None."""
    for d0, d1, ab in faixas:
        if d0 - folga <= d <= d1 + folga and ab.peitoril - folga <= altura <= ab.peitoril + ab.altura + folga:
            return ab
    return None


class VistaParede(object):
    """Uma parede (segmento do contorno) vista de frente, de dentro do ambiente.

    Coordenadas da vista: s = posição horizontal (m, da esquerda para a direita
    de quem olha a parede), z = altura acima do piso.
    """

    def __init__(self, ambiente, a, b, loop, pe_direito):
        self.ambiente = ambiente
        self.a = a
        self.b = b
        self.loop = loop
        self.comp = distancia(a, b)
        self.u = _unitario(a, b)
        self.normal = normal_interna(ambiente, a, b, loop)
        # Quem está dentro olha para -normal; a direita dele é (-ny, nx).
        direita = (-self.normal[1], self.normal[0])
        self.invertida = direita[0] * self.u[0] + direita[1] * self.u[1] < 0
        self.pe_direito = pe_direito

    def s_de_distancia(self, d):
        """Distância a partir de a -> posição s na vista."""
        return self.comp - d if self.invertida else d

    def s_de(self, p):
        d = (p[0] - self.a[0]) * self.u[0] + (p[1] - self.a[1]) * self.u[1]
        return self.s_de_distancia(d)

    def ponto_de(self, s):
        s = max(0.0, min(self.comp, s))
        d = self.comp - s if self.invertida else s
        return (self.a[0] + self.u[0] * d, self.a[1] + self.u[1] * d)

    def contem(self, ponto):
        """O ponto de parede está nesta parede?"""
        if not ponto.de_parede:
            return False
        r = segmento_mais_proximo(self.ambiente, (ponto.x, ponto.y))
        return r is not None and r[1] == self.a and r[2] == self.b

    def faixas(self, aberturas):
        """Aberturas desta parede em coordenadas da vista: [(s0, s1, abertura)]."""
        saida = []
        for d0, d1, ab in aberturas_no_segmento(self.a, self.b, aberturas):
            s0, s1 = sorted((self.s_de_distancia(d0), self.s_de_distancia(d1)))
            saida.append((s0, s1, ab))
        saida.sort(key=lambda f: f[0])
        return saida

    def cotas(self, pontos, aberturas):
        """Cotas da vista: cadeia horizontal no piso e altura de cada ponto."""
        meus = [p for p in pontos if self.contem(p)]
        estacoes = [(self.s_de((p.x, p.y)), p) for p in meus]
        for s0, s1, _ in self.faixas(aberturas):
            estacoes.append((s0, None))
            estacoes.append((s1, None))
        cotas = cotas_em_cadeia((0.0, 0.0), (self.comp, 0.0), estacoes, (0.0, -1.0))
        for p in meus:
            s = self.s_de((p.x, p.y))
            cotas.append(Cota((s, 0.0), (s, p.altura), p, (s, 0.0), (0.0, 1.0),
                              self.pe_direito, (1.0, 0.0), afastar=False, eixo="v"))
        return cotas


# Classificação de ambientes ------------------------------------------------

_ACENTOS = {
    u"á": u"a", u"à": u"a", u"â": u"a", u"ã": u"a", u"ä": u"a",
    u"é": u"e", u"ê": u"e", u"è": u"e",
    u"í": u"i", u"î": u"i",
    u"ó": u"o", u"ô": u"o", u"õ": u"o", u"ö": u"o",
    u"ú": u"u", u"ü": u"u",
    u"ç": u"c",
}


def normalizar(texto):
    """Minúsculas, sem acento e sem espaços extras: 'Á. Serviço ' -> 'a. servico'."""
    if not texto:
        return u""
    t = u"".join(_ACENTOS.get(c, c) for c in texto.lower())
    return u" ".join(t.split())


def _palavras(texto):
    """Normaliza e troca separadores por espaço: 'Sala/Cozinha' -> 'sala cozinha'."""
    t = normalizar(texto)
    for c in u"/-,;()+_":
        t = t.replace(c, u" ")
    return u" ".join(t.split())


def classificar_ambiente(nome, termos, ordem, padrao=None):
    """Sugere o tipo do ambiente pelo nome. termos = {tipo: [termo, ...]}.

    Um termo casa se o nome o contém como palavra (ex.: 'BWC Suíte' -> banheiro).
    `ordem` define a prioridade quando mais de um tipo casa: 'Suíte com BWC' é
    banheiro se 'banheiro' vier antes. Retorna `padrao` se nada casar.
    """
    n = _palavras(nome)
    if not n:
        return padrao
    for tipo in ordem:
        for termo in termos.get(tipo, []):
            t = _palavras(termo)
            if t and (u" " + t + u" ") in (u" " + n + u" "):
                return tipo
    return padrao


# Conversão entre metros e a tela -------------------------------------------

class Transformacao(object):
    """Converte metros (planta) em pixels (tela) e vice-versa.

    Mantém a proporção, centraliza o desenho e inverte o eixo Y
    (na tela o Y cresce para baixo; na planta, para cima).
    """

    def __init__(self, limites, largura, altura, margem=30.0):
        xmin, ymin, xmax, ymax = limites
        dx = max(xmax - xmin, 1e-6)
        dy = max(ymax - ymin, 1e-6)
        self.escala = min((largura - 2 * margem) / dx, (altura - 2 * margem) / dy)
        self.escala = max(self.escala, 1e-6)
        # Sobra de espaço para centralizar
        self.ox = (largura - dx * self.escala) / 2.0
        self.oy = (altura - dy * self.escala) / 2.0
        self.xmin = xmin
        self.ymin = ymin
        self.altura = altura

    def para_tela(self, p):
        x = self.ox + (p[0] - self.xmin) * self.escala
        y = self.altura - (self.oy + (p[1] - self.ymin) * self.escala)
        return (x, y)

    def para_planta(self, s):
        x = (s[0] - self.ox) / self.escala + self.xmin
        y = (self.altura - s[1] - self.oy) / self.escala + self.ymin
        return (x, y)
