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

    @property
    def de_parede(self):
        return self.tipo in TIPOS_PAREDE


class Ambiente(object):
    """Um ambiente (Room) lido do Revit.

    loops: lista de contornos; cada contorno é uma lista de (x, y) em metros,
    fechado implicitamente (o último ponto liga no primeiro).
    """

    def __init__(self, id, nome, numero, nivel_id, nivel_nome, loops):
        self.id = id
        self.nome = nome
        self.numero = numero
        self.nivel_id = nivel_id
        self.nivel_nome = nivel_nome
        self.loops = loops
        self.tipo_area = None  # "molhada", "seca" ou None (definido pela classificação)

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


def classificar_ambiente(nome, termos):
    """Sugere 'molhada' ou 'seca' pelo nome. termos = {'molhada': [...], 'seca': [...]}.

    Um termo casa se o nome começa com ele ou o contém como palavra
    (ex.: 'BWC Suíte' -> molhada). Retorna None se nada casar.
    Molhada tem prioridade: 'Suíte com BWC' é tratado como molhada.
    """
    n = normalizar(nome)
    if not n:
        return None
    for tipo in ("molhada", "seca"):
        for termo in termos.get(tipo, []):
            t = normalizar(termo)
            if t and (n == t or n.startswith(t + u" ") or (u" " + t + u" ") in (u" " + n + u" ")):
                return tipo
    return None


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
