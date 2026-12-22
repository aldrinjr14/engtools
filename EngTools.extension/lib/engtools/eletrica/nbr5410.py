# -*- coding: utf-8 -*-
"""Sugestão de pontos pelo mínimo da NBR 5410 (locais de habitação, item 9.5.2).

Como modelo.py, não depende do Revit: tudo em metros e testado fora dele.

O que a sugestão NÃO sabe, e o usuário ajusta na pré-visualização:
- onde ficam bancada, lavatório e box (a norma tem exigências para esses locais);
- se um trecho do contorno é parede ou só linha separadora de ambiente.
"""
import math

from engtools.eletrica import modelo as m

# Tipos de ambiente, na ordem em que os nomes são testados. Os mais específicos
# vêm antes: "Suíte com BWC" é banheiro, e "Sala/Cozinha" é cozinha.
TIPOS_AMBIENTE = ("banheiro", "cozinha_servico", "varanda", "sala_dormitorio", "outros")
NOMES_AMBIENTE = {
    "banheiro": u"Banheiro",
    "cozinha_servico": u"Cozinha e serviço",
    "varanda": u"Varanda",
    "sala_dormitorio": u"Sala e dormitório",
    "outros": u"Outros",
}

FOLGA_CANTO = 0.15        # distância mínima até o canto da parede (m)
FOLGA_ABERTURA = 0.15     # distância mínima até a borda de porta ou janela (m)
FOLGA_PONTO = 0.15        # distância mínima até outro ponto na mesma altura (m)
SEGMENTO_MINIMO = 0.30    # trechos menores (requadros, dentes) só em último caso (m)
PASSO_BUSCA = 0.10        # precisão da busca de posições (m)


# Quantidades ---------------------------------------------------------------

def area(ambiente):
    """Área do contorno externo menos os furos (m²)."""
    externo = ambiente.indice_loop_externo()
    total = 0.0
    for i, loop in enumerate(ambiente.loops):
        a = abs(m.area_assinada(loop))
        total += a if i == externo else -a
    return total


def perimetro(ambiente):
    """Perímetro do contorno externo (m), sem descontar portas (a favor da segurança)."""
    externo = ambiente.indice_loop_externo()
    return sum(m.distancia(a, b) for a, b, loop in ambiente.segmentos() if loop == externo)


def _por_perimetro(comprimento, passo):
    """Um ponto a cada `passo` metros, OU FRAÇÃO. A folga evita que 10,0000001 / 5 dê 3."""
    return max(1, int(math.ceil(comprimento / passo - 1e-6)))


def tomadas_minimas(tipo, area_m2, perimetro_m):
    """Quantidade mínima de pontos de tomada do ambiente."""
    if tipo in ("banheiro", "varanda"):
        return 1
    if tipo == "cozinha_servico":
        return _por_perimetro(perimetro_m, 3.5)
    if tipo == "sala_dormitorio":
        return _por_perimetro(perimetro_m, 5.0)
    if area_m2 <= 6.0 + 1e-6:
        return 1
    return _por_perimetro(perimetro_m, 5.0)


def minimos(ambiente, tipo):
    """(tomadas, pontos de luz no teto) exigidos no ambiente."""
    return tomadas_minimas(tipo, area(ambiente), perimetro(ambiente)), 1


# Posições das tomadas ------------------------------------------------------

def _subtrair(intervalos, ini, fim):
    """Tira a faixa ini..fim de uma lista de intervalos."""
    saida = []
    for a, b in intervalos:
        if fim <= a or ini >= b:
            saida.append((a, b))
            continue
        if ini > a:
            saida.append((a, ini))
        if fim < b:
            saida.append((fim, b))
    return saida


def _trechos(ambiente, altura, aberturas, obstaculos, minimo):
    externo = ambiente.indice_loop_externo()
    saida = []
    base = 0.0  # posição do início da parede, medida ao longo do perímetro
    for a, b, loop in ambiente.segmentos():
        if loop != externo:
            continue
        comp = m.distancia(a, b)
        if comp >= minimo:
            folga = min(FOLGA_CANTO, comp / 4.0)
            livres = [(folga, comp - folga)]
            for d0, d1, ab in m.aberturas_no_segmento(a, b, aberturas):
                # Só atrapalha se estiver na altura do ponto (sob a janela pode).
                if ab.peitoril - 0.05 <= altura <= ab.peitoril + ab.altura + 0.05:
                    livres = _subtrair(livres, d0 - FOLGA_ABERTURA, d1 + FOLGA_ABERTURA)
            for p in obstaculos:
                if abs(p.altura - altura) >= FOLGA_PONTO:
                    continue
                q, _, d = m.projetar_no_segmento((p.x, p.y), a, b)
                if d < 0.05:
                    centro = m.distancia(a, q)
                    livres = _subtrair(livres, centro - FOLGA_PONTO, centro + FOLGA_PONTO)
            for d0, d1 in livres:
                if d1 - d0 > 1e-6:
                    saida.append((a, b, loop, d0, d1, base))
        base += comp
    return saida


def trechos_livres(ambiente, altura, aberturas=(), obstaculos=()):
    """Partes do contorno externo onde cabe um ponto na altura dada.

    Retorna [(a, b, loop, d0, d1, base)]: o ponto pode ficar entre d0 e d1,
    medidos a partir de a.
    """
    return (_trechos(ambiente, altura, aberturas, obstaculos, SEGMENTO_MINIMO)
            or _trechos(ambiente, altura, aberturas, obstaculos, 0.0))


def _posicao(ambiente, trecho, d, ajuste_graus):
    a, b, loop = trecho[:3]
    comp = m.distancia(a, b)
    x = a[0] + (b[0] - a[0]) * d / comp
    y = a[1] + (b[1] - a[1]) * d / comp
    normal = m.normal_interna(ambiente, a, b, loop)
    return x, y, m.rotacao_para_dentro(normal, ajuste_graus)


def _distribuir(trechos, quantidade):
    """Espaça os pontos por igual ao longo dos trechos livres. Retorna [(trecho, d)]."""
    livre = sum(t[4] - t[3] for t in trechos)
    saida = []
    for k in range(quantidade):
        alvo = (k + 0.5) * livre / quantidade
        for t in trechos:
            tamanho = t[4] - t[3]
            if alvo <= tamanho or t is trechos[-1]:
                saida.append((t, t[3] + min(alvo, tamanho)))
                break
            alvo -= tamanho
    return saida


def _completar(ambiente, trechos, quantidade, tomadas):
    """Põe cada ponto novo no lugar mais distante das tomadas que já existem."""
    total = perimetro(ambiente)
    externo = ambiente.indice_loop_externo()
    ocupadas = []
    for p in tomadas:
        base = 0.0
        melhor = None
        for a, b, loop in ambiente.segmentos():
            if loop != externo:
                continue
            q, _, d = m.projetar_no_segmento((p.x, p.y), a, b)
            if melhor is None or d < melhor[0]:
                melhor = (d, base + m.distancia(a, q))
            base += m.distancia(a, b)
        ocupadas.append(melhor[1])

    candidatos = []
    for t in trechos:
        n = max(1, int(math.ceil((t[4] - t[3]) / PASSO_BUSCA)))
        for k in range(n + 1):
            candidatos.append((t, t[3] + (t[4] - t[3]) * k / float(n)))

    def afastamento(c):
        s = c[0][5] + c[1]
        # O perímetro é um circuito fechado: vale o caminho mais curto.
        return min(min(abs(s - o), total - abs(s - o)) for o in ocupadas)

    saida = []
    for _ in range(quantidade):
        melhor = max(candidatos, key=afastamento)
        if afastamento(melhor) < FOLGA_PONTO:
            break  # não há mais espaço
        saida.append(melhor)
        ocupadas.append(melhor[0][5] + melhor[1])
    return saida


def posicoes_tomadas(ambiente, quantidade, altura, aberturas=(), tomadas=(), obstaculos=(), ajuste_graus=0.0):
    """Posições sugeridas para `quantidade` tomadas novas: [(x, y, rotacao)].

    tomadas: as que o ambiente já tem. obstaculos: outros pontos de parede.
    Pode devolver menos que o pedido se faltar parede livre.
    """
    if quantidade <= 0:
        return []
    trechos = trechos_livres(ambiente, altura, aberturas, obstaculos)
    if not trechos:
        return []
    if tomadas:
        escolhidas = _completar(ambiente, trechos, quantidade, tomadas)
    else:
        escolhidas = _distribuir(trechos, quantidade)
    return [_posicao(ambiente, t, d, ajuste_graus) for t, d in escolhidas]


# Posição da luz ------------------------------------------------------------

def centro(ambiente):
    """Centro do ambiente para o ponto de luz.

    Usa o centro geométrico. Se ele cair fora do ambiente, num pilar ou colado
    na parede (ex.: planta em L), usa o ponto mais afastado do contorno.
    """
    pts = ambiente.loops[ambiente.indice_loop_externo()]
    a = m.area_assinada(pts)
    # Conta relativa ao primeiro vértice: evita perda de precisão longe da origem.
    x0, y0 = pts[0]
    cx = cy = 0.0
    for k in range(len(pts)):
        x1, y1 = pts[k][0] - x0, pts[k][1] - y0
        x2, y2 = pts[(k + 1) % len(pts)][0] - x0, pts[(k + 1) % len(pts)][1] - y0
        f = x1 * y2 - x2 * y1
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    c = (x0 + cx / (6.0 * a), y0 + cy / (6.0 * a))

    xmin, ymin, xmax, ymax = ambiente.limites()
    folga = min(0.5, min(xmax - xmin, ymax - ymin) / 4.0)
    if m.ambiente_contem(ambiente, c, 0.0) and m.distancia_ao_contorno(ambiente, c) >= folga:
        return c
    melhor = None
    n = 30
    for i in range(1, n):
        for j in range(1, n):
            p = (xmin + (xmax - xmin) * i / float(n), ymin + (ymax - ymin) * j / float(n))
            if not m.ambiente_contem(ambiente, p, 0.0):
                continue
            d = m.distancia_ao_contorno(ambiente, p)
            if melhor is None or d > melhor[0] + 1e-9:
                melhor = (d, p)
    return melhor[1] if melhor else c
