# -*- coding: utf-8 -*-
"""Janela de pré-visualização da ferramenta Pontos (planta, vista por parede e modo NBR 5410).

As posições são ajustadas pelas cotas da planta: clique no número de uma
cota, digite o novo valor e tecle Enter (Esc cancela). No seletor "Vista"
(ou clicando no rótulo P1, P2... da planta) cada parede aparece de frente,
com portas e janelas, para ajustar posição e altura dos pontos.

Nada aqui mexe no modelo do Revit. A janela só monta a lista `self.pontos`.
Se o usuário aprovar, o script do botão chama `criacao.aplicar_alteracoes`.
"""
import math
import os

from engtools.dotnet import carregar

carregar("PresentationFramework", "PresentationCore", "WindowsBase")
from System.Windows import FontWeights, Point as WPoint, Size, Visibility  # noqa: E402
from System.Windows.Controls import Canvas, TextBlock, TextBox  # noqa: E402
from System.Windows.Input import Cursors, Key  # noqa: E402
from System.Windows.Media import Color, PointCollection, RotateTransform, SolidColorBrush  # noqa: E402
from System.Windows.Shapes import Ellipse, Line, Polygon, Rectangle  # noqa: E402

from pyrevit import forms  # noqa: E402

from engtools.eletrica import modelo as m  # noqa: E402
from engtools.eletrica import nbr5410 as nbr  # noqa: E402

XAML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pontos.xaml")

CORES = {
    "tomada": (215, 40, 40),
    "logica": (30, 100, 220),
    "lum_teto": (240, 150, 0),
    "lum_parede": (140, 60, 200),
}
RAIO = 6.0          # raio do ponto na tela (pixels)
TOL_CLIQUE = 9.0    # distância para considerar que o clique pegou um ponto
TOL_COTA = 14.0     # distância para considerar que o clique pegou o número de uma cota
AFASTAMENTO_COTA = 18.0  # pixels entre a parede e a linha de cota
COR_COTA = (20, 70, 150)
COR_COTA_FIXA = (130, 130, 130)
CORES_ABERTURA = {"porta": (190, 140, 90), "janela": (110, 170, 225)}
COR_CONFLITO = (255, 120, 0)
PASSO_ALTURA = 0.05      # arrastar na vista por parede arredonda a altura a 5 cm
FOLGA_CANTO = 0.02       # na vista por parede o ponto não encosta no canto (m)
PE_DIREITO_PADRAO = 2.80


def _pincel(rgb):
    return SolidColorBrush(Color.FromRgb(rgb[0], rgb[1], rgb[2]))


def _num(texto):
    """Aceita vírgula ou ponto como separador decimal."""
    return float(texto.strip().replace(",", "."))


def _fmt(valor):
    return (u"%.2f" % valor).replace(u".", u",")


class JanelaPontos(forms.WPFWindow):

    def __init__(self, dados, cfg):
        forms.WPFWindow.__init__(self, XAML)
        self.dados = dados
        self.pontos = list(dados.existentes)  # pontos já no modelo entram editáveis
        self.excluidos = []  # pontos existentes que o usuário excluiu na pré-visualização
        self.aprovado = False
        self.amb = None
        self.sel = None
        self.arrastando = False
        self.transf = None
        self._carregando = False
        self.cotas_tela = []   # [(x, y, cota)] posição do número de cada cota na tela
        self.editor = None     # caixa de texto aberta sobre uma cota
        self.cota_editada = None
        self.vista = None      # None = planta; VistaParede = vista de uma parede
        self.segmentos = []    # paredes do ambiente atual, na ordem do seletor
        self.rotulos_parede = []  # [(x, y, indice)] rótulos P1, P2... na planta
        self._faixas = {}      # cache: (a, b) -> aberturas da parede
        self.alturas = cfg.get("alturas_parede", {"baixo": 0.30, "medio": 1.10, "alto": 2.10})
        self.ajuste = float(cfg.get("rotacao_ajuste_graus", 0.0))
        self.alturas_nbr = cfg.get("nbr5410", {}).get("altura_tomada", {})

        # Família inicial de cada tipo: a última usada (preferência salva) ou a primeira da lista.
        preferidas = cfg.get("ultimas_familias", {})
        self.familia_escolhida = {}
        for tipo in m.TIPOS:
            opcoes = dados.simbolos.get(tipo, [])
            escolhido = None
            for sid, nome in opcoes:
                if nome == preferidas.get(tipo):
                    escolhido = sid
            if escolhido is None and opcoes:
                escolhido = opcoes[0][0]
            self.familia_escolhida[tipo] = escolhido

        # Tipo da NBR 5410 sugerido pelo nome (o usuário pode trocar).
        termos = cfg.get("tipos_ambiente", {})
        for a in dados.ambientes:
            a.tipo_area = m.classificar_ambiente(a.nome, termos, nbr.TIPOS_AMBIENTE, "outros")

        self._carregando = True
        for tipo in m.TIPOS:
            self.cb_tipo.Items.Add(m.NOMES_TIPO[tipo])
        for _, nome, elev in dados.niveis:
            self.cb_nivel.Items.Add(u"{0} ({1} m)".format(nome, _fmt(elev)))
        for tipo in nbr.TIPOS_AMBIENTE:
            self.cb_tipo_area.Items.Add(nbr.NOMES_AMBIENTE[tipo])
        for a in dados.ambientes:
            self.lst_ambientes.Items.Add(self._rotulo_ambiente(a))
        self._carregando = False

        self.cb_tipo.SelectedIndex = 0
        if dados.ambientes:
            self.lst_ambientes.SelectedIndex = 0
        self._atualizar_resumo()
        portas = len([a for a in dados.aberturas if a.tipo == "porta"])
        janelas = len(dados.aberturas) - portas
        texto = u"{0} ponto(s) já no modelo carregado(s) para edição. Lidas {1} porta(s) e {2} janela(s).".format(
            len(dados.existentes), portas, janelas)
        if dados.fora_de_ambiente:
            texto += u" {0} ponto(s) fora de ambientes ficaram de fora.".format(dados.fora_de_ambiente)
        self._status(texto)

    # Auxiliares ------------------------------------------------------------

    @property
    def tipo_atual(self):
        i = self.cb_tipo.SelectedIndex
        return m.TIPOS[i] if i >= 0 else "tomada"

    def _rotulo_ambiente(self, a):
        return u"{0} [{1}]  ({2})".format(a.rotulo(), nbr.NOMES_AMBIENTE[a.tipo_area].lower(), a.nivel_nome)

    def _status(self, texto):
        self.txt_status.Text = texto or u""

    def _nivel_forro(self):
        k = self.cb_nivel.SelectedIndex
        if 0 <= k < len(self.dados.niveis):
            return self.dados.niveis[k][0]
        return self.amb.nivel_id

    def _indice_nivel_forro(self, amb):
        """Índice do nível logo acima do ambiente (o do próprio ambiente, se for o último)."""
        ids = [n[0] for n in self.dados.niveis]
        if amb.nivel_id not in ids:
            return -1
        return min(ids.index(amb.nivel_id) + 1, len(ids) - 1)

    def _nome_nivel(self, nivel_id):
        for i, nome, _ in self.dados.niveis:
            if i == nivel_id:
                return nome
        return u"?"

    def _nome_familia(self, p):
        for sid, nome in self.dados.simbolos.get(p.tipo, []):
            if sid == p.simbolo_id:
                return nome
        return u"?"

    def _pontos_do_ambiente(self):
        return [p for p in self.pontos if self.amb is not None and p.ambiente_id == self.amb.id]

    def _faixas_da_parede(self, a, b):
        chave = (a, b)
        if chave not in self._faixas:
            self._faixas[chave] = m.aberturas_no_segmento(a, b, self.dados.aberturas)
        return self._faixas[chave]

    def _abertura_do_ponto(self, p, amb=None):
        """Porta ou janela sobre a qual o ponto de parede está, ou None."""
        amb = amb or self.amb
        if amb is None or not p.de_parede:
            return None
        r = m.segmento_mais_proximo(amb, (p.x, p.y))
        if r is None:
            return None
        q, a, b, _ = r
        return m.ponto_em_abertura(m.distancia(a, q), p.altura, self._faixas_da_parede(a, b))

    def _pe_direito(self):
        if self.amb.altura:
            return self.amb.altura
        elev = dict((i, e) for i, _, e in self.dados.niveis)
        base = elev.get(self.amb.nivel_id)
        acima = sorted(e for e in elev.values() if base is not None and e > base + 0.5)
        if acima:
            return acima[0] - base
        return PE_DIREITO_PADRAO

    def _pos(self, p):
        """Posição do ponto no desenho atual: planta (x, y) ou parede (s, altura)."""
        if self.vista is None:
            return (p.x, p.y)
        return (self.vista.s_de((p.x, p.y)), p.altura)

    def _pontos_visiveis(self):
        pts = self._pontos_do_ambiente()
        if self.vista is None:
            return pts
        return [p for p in pts if self.vista.contem(p)]

    def _por_na_parede(self, p, s):
        """Vista por parede: coloca o ponto na posição s desta parede."""
        v = self.vista
        s = max(FOLGA_CANTO, min(v.comp - FOLGA_CANTO, s))
        p.x, p.y = v.ponto_de(s)
        p.rotacao = m.rotacao_para_dentro(v.normal, self.ajuste)

    def _altura_arrastada(self, z):
        z = round(z / PASSO_ALTURA) * PASSO_ALTURA
        return max(0.0, min(self.vista.pe_direito, z))

    def _mover(self, p, xy):
        """Move o ponto. Pontos de parede grudam no contorno e giram para dentro."""
        if p.de_parede:
            r = m.encaixar_na_parede(self.amb, xy, self.ajuste)
            if r is not None:
                q, rot, _ = r
                p.x, p.y = q
                p.rotacao = rot
                return
        p.x, p.y = xy

    def _novo_ponto(self, xy):
        tipo = self.tipo_atual
        simbolo = self.familia_escolhida.get(tipo)
        if simbolo is None:
            self._status(u"Não há família baseada em nível para {0} neste modelo.".format(m.NOMES_TIPO[tipo]))
            return None
        if tipo in m.TIPOS_PAREDE:
            altura = float(self.alturas.get(m.ALTURA_PADRAO_TIPO[tipo], 0.30))
            nivel = self.amb.nivel_id
        else:
            altura = 0.0
            nivel = self._nivel_forro()
        p = m.Ponto(tipo, xy[0], xy[1], altura, self.amb.id, simbolo, nivel)
        self._mover(p, xy)
        self.pontos.append(p)
        self._status(u"")
        return p

    def _ponto_na_tela(self, s):
        for p in reversed(self._pontos_visiveis()):
            t = self.transf.para_tela(self._pos(p))
            if (t[0] - s[0]) ** 2 + (t[1] - s[1]) ** 2 <= TOL_CLIQUE ** 2:
                return p
        return None

    # Desenho ---------------------------------------------------------------

    def _linha(self, a, b, espessura=1.0, rgb=COR_COTA):
        ln = Line()
        ln.X1, ln.Y1, ln.X2, ln.Y2 = a[0], a[1], b[0], b[1]
        ln.Stroke = _pincel(rgb)
        ln.StrokeThickness = espessura
        self.canvas.Children.Add(ln)

    def _desenhar_cota(self, cota):
        a = self.transf.para_tela(cota.ini)
        b = self.transf.para_tela(cota.fim)
        dx, dy = b[0] - a[0], b[1] - a[1]
        comp = math.hypot(dx, dy)
        if comp < 3:
            return
        cor = COR_COTA if cota.editavel else COR_COTA_FIXA
        ux, uy = dx / comp, dy / comp
        nx, ny = cota.normal[0], -cota.normal[1]  # na tela o Y é invertido
        off = AFASTAMENTO_COTA if cota.afastar else 0.0
        a2 = (a[0] + nx * off, a[1] + ny * off)
        b2 = (b[0] + nx * off, b[1] + ny * off)
        if cota.afastar:  # linhas de chamada da parede até a linha de cota
            self._linha(a, (a2[0] + nx * 4, a2[1] + ny * 4), 0.6, cor)
            self._linha(b, (b2[0] + nx * 4, b2[1] + ny * 4), 0.6, cor)
        self._linha(a2, b2, 0.8, cor)
        tx, ty = (ux + nx) * 3.5, (uy + ny) * 3.5  # traço inclinado nas pontas
        for q in (a2, b2):
            self._linha((q[0] - tx, q[1] - ty), (q[0] + tx, q[1] + ty), 1.4, cor)

        tb = TextBlock()
        tb.Text = _fmt(cota.valor)
        tb.FontSize = 11
        tb.Foreground = _pincel(cor)
        tb.Background = _pincel((255, 255, 255))
        if cota.editavel:
            tb.Cursor = Cursors.Hand
            tb.ToolTip = u"Clique para editar"
        tb.Measure(Size(1e4, 1e4))
        w, h = tb.DesiredSize.Width, tb.DesiredSize.Height
        cx = (a2[0] + b2[0]) / 2.0 + nx * 9
        cy = (a2[1] + b2[1]) / 2.0 + ny * 9
        ang = math.degrees(math.atan2(uy, ux))
        if ang > 90:
            ang -= 180
        elif ang <= -90:
            ang += 180
        tb.RenderTransform = RotateTransform(ang, w / 2.0, h / 2.0)
        Canvas.SetLeft(tb, cx - w / 2.0)
        Canvas.SetTop(tb, cy - h / 2.0)
        self.canvas.Children.Add(tb)
        if cota.editavel:
            self.cotas_tela.append((cx, cy, cota))

    def _texto(self, texto, x, y, rgb=(60, 60, 60), tamanho=11, negrito=False):
        tb = TextBlock()
        tb.Text = texto
        tb.FontSize = tamanho
        tb.Foreground = _pincel(rgb)
        if negrito:
            tb.FontWeight = FontWeights.Bold
        tb.Measure(Size(1e4, 1e4))
        Canvas.SetLeft(tb, x - tb.DesiredSize.Width / 2.0)
        Canvas.SetTop(tb, y - tb.DesiredSize.Height / 2.0)
        self.canvas.Children.Add(tb)
        return tb

    def _poligono(self, pts, borda, preenchimento, espessura=1.0, dica=None):
        poly = Polygon()
        pc = PointCollection()
        for p in pts:
            s = self.transf.para_tela(p)
            pc.Add(WPoint(s[0], s[1]))
        poly.Points = pc
        poly.Stroke = _pincel(borda)
        poly.StrokeThickness = espessura
        poly.Fill = _pincel(preenchimento)
        if dica:
            poly.ToolTip = dica
        self.canvas.Children.Add(poly)

    def _desenhar_ponto(self, p):
        s = self.transf.para_tela(self._pos(p))
        raio = RAIO + (3 if p is self.sel else 0)
        conflito = self._abertura_do_ponto(p)
        if conflito is not None:  # anel laranja por fora
            anel = Ellipse()
            anel.Width = anel.Height = 2 * (raio + 4)
            anel.Stroke = _pincel(COR_CONFLITO)
            anel.StrokeThickness = 3
            Canvas.SetLeft(anel, s[0] - raio - 4)
            Canvas.SetTop(anel, s[1] - raio - 4)
            self.canvas.Children.Add(anel)
        e = Ellipse()
        e.Width = e.Height = 2 * raio
        if p.existente and not p.alterado:
            # Vazado = já está no modelo e não foi mexido.
            e.Fill = _pincel((255, 255, 255))
            e.Stroke = _pincel(CORES[p.tipo])
            e.StrokeThickness = 3
        else:
            e.Fill = _pincel(CORES[p.tipo])
        if p is self.sel:
            e.Stroke = _pincel((0, 0, 0))
            e.StrokeThickness = 2.5
        dica = u"{0} | h = {1} m".format(m.NOMES_TIPO[p.tipo], _fmt(p.altura))
        if p.existente:
            dica += u" | já no modelo" + (u" (alterado)" if p.alterado else u"")
        if conflito is not None:
            dica += u" | sobre " + conflito.nome
        e.ToolTip = dica
        Canvas.SetLeft(e, s[0] - raio)
        Canvas.SetTop(e, s[1] - raio)
        self.canvas.Children.Add(e)

    def _desenhar_aberturas_planta(self):
        for a, b, _ in self.segmentos:
            u = (b[0] - a[0], b[1] - a[1])
            comp = m.distancia(a, b)
            for d0, d1, ab in self._faixas_da_parede(a, b):
                p0 = (a[0] + u[0] * d0 / comp, a[1] + u[1] * d0 / comp)
                p1 = (a[0] + u[0] * d1 / comp, a[1] + u[1] * d1 / comp)
                ln = Line()
                s0, s1 = self.transf.para_tela(p0), self.transf.para_tela(p1)
                ln.X1, ln.Y1, ln.X2, ln.Y2 = s0[0], s0[1], s1[0], s1[1]
                ln.Stroke = _pincel(CORES_ABERTURA.get(ab.tipo, (150, 150, 150)))
                ln.StrokeThickness = 6
                ln.ToolTip = ab.nome
                self.canvas.Children.Add(ln)

    def _desenhar_rotulos_parede(self):
        """Rótulos P1, P2... por fora de cada parede; clicar abre a vista dela."""
        for k, (a, b, loop) in enumerate(self.segmentos):
            sa, sb = self.transf.para_tela(a), self.transf.para_tela(b)
            if m.distancia(sa, sb) < 30:
                continue
            n = m.normal_interna(self.amb, a, b, loop)
            cx = (sa[0] + sb[0]) / 2.0 - n[0] * 14
            cy = (sa[1] + sb[1]) / 2.0 + n[1] * 14
            tb = self._texto(u"P{0}".format(k + 1), cx, cy, (110, 110, 110), 10, True)
            tb.Cursor = Cursors.Hand
            tb.ToolTip = u"Ver a parede {0} de frente".format(k + 1)
            self.rotulos_parede.append((cx, cy, k))

    def _desenhar_cotas(self):
        pts = self._pontos_do_ambiente()
        cotas = m.cotas_de_parede(self.amb, pts)
        for p in pts:
            if not p.de_parede:
                cotas.extend(m.cotas_de_teto(self.amb, p))
        for cota in cotas:
            self._desenhar_cota(cota)

    def _cota_na_tela(self, s):
        for cx, cy, cota in self.cotas_tela:
            if (cx - s[0]) ** 2 + (cy - s[1]) ** 2 <= TOL_COTA ** 2:
                return cx, cy, cota
        return None

    # Edição de cota --------------------------------------------------------

    def _abrir_editor(self, cx, cy, cota):
        tb = TextBox()
        tb.Width = 64
        tb.Text = _fmt(cota.valor)
        Canvas.SetLeft(tb, cx - 32)
        Canvas.SetTop(tb, cy - 11)
        tb.KeyDown += self._editor_tecla
        tb.LostKeyboardFocus += self._editor_saiu
        self.editor = tb
        self.cota_editada = cota
        self.canvas.Children.Add(tb)
        tb.Focus()
        tb.SelectAll()
        self._status(u"Digite o novo valor da cota (m) e tecle Enter. Esc cancela.")

    def _fechar_editor(self):
        tb = self.editor
        self.editor = None
        self.cota_editada = None
        if tb is not None and self.canvas.Children.Contains(tb):
            self.canvas.Children.Remove(tb)

    def _editor_tecla(self, sender, e):
        if e.Key == Key.Escape:
            self._fechar_editor()
            self._status(u"")
            e.Handled = True
        elif e.Key == Key.Enter or e.Key == Key.Return:
            cota = self.cota_editada
            try:
                valor = _num(sender.Text)
            except ValueError:
                self._status(u"Valor inválido. Use números, ex.: 1,25")
                e.Handled = True
                return
            self._fechar_editor()
            if cota is not None:
                nova = cota.nova_posicao(valor)
                if self.vista is None:
                    self._mover(cota.ponto, nova)
                elif cota.eixo == "v":
                    cota.ponto.altura = nova[1]
                else:
                    self._por_na_parede(cota.ponto, nova[0])
                self.sel = cota.ponto
                if valor > cota.maximo + 1e-9:
                    self._status(u"A cota foi limitada a {0} m (fim do ambiente).".format(_fmt(cota.maximo)))
                else:
                    self._status(u"")
            self._atualizar_tudo()
            e.Handled = True

    def _editor_saiu(self, sender, e):
        if self.editor is sender:
            self._fechar_editor()

    def _redesenhar(self):
        c = self.canvas
        self.editor = None
        self.cota_editada = None
        self.cotas_tela = []
        self.rotulos_parede = []
        c.Children.Clear()
        if self.amb is None or c.ActualWidth < 20 or c.ActualHeight < 20:
            return
        if self.vista is not None:
            self._redesenhar_parede()
            return
        self.transf = m.Transformacao(self.amb.limites(), c.ActualWidth, c.ActualHeight)

        # Contorno externo primeiro (preenchido); furos depois (em branco).
        externo = self.amb.indice_loop_externo()
        ordem = [externo] + [i for i in range(len(self.amb.loops)) if i != externo]
        for i in ordem:
            fundo = (235, 242, 250) if i == externo else (255, 255, 255)
            self._poligono(self.amb.loops[i], (60, 60, 60), fundo, 2)
        self._desenhar_aberturas_planta()
        self._desenhar_rotulos_parede()

        for q in self.dados.quadros:
            if q["ambiente_id"] != self.amb.id:
                continue
            s = self.transf.para_tela((q["x"], q["y"]))
            r = Rectangle()
            r.Width = r.Height = 14
            r.Fill = _pincel((120, 120, 120))
            r.ToolTip = q["nome"]
            Canvas.SetLeft(r, s[0] - 7)
            Canvas.SetTop(r, s[1] - 7)
            c.Children.Add(r)

        for p in self._pontos_do_ambiente():
            self._desenhar_ponto(p)
        self._desenhar_cotas()

    def _redesenhar_parede(self):
        v = self.vista
        c = self.canvas
        L, H = v.comp, v.pe_direito
        self.transf = m.Transformacao((0.0, 0.0, L, H), c.ActualWidth, c.ActualHeight, margem=60.0)
        self._poligono([(0, 0), (L, 0), (L, H), (0, H)], (60, 60, 60), (246, 244, 238), 2)
        for s0, s1, ab in v.faixas(self.dados.aberturas):
            z0 = min(ab.peitoril, H)
            z1 = min(ab.peitoril + ab.altura, H)
            if z1 - z0 < 1e-3:
                continue
            cor = CORES_ABERTURA.get(ab.tipo, (150, 150, 150))
            self._poligono([(s0, z0), (s1, z0), (s1, z1), (s0, z1)], cor, (255, 255, 255), 2, ab.nome)
            meio = self.transf.para_tela(((s0 + s1) / 2.0, (z0 + z1) / 2.0))
            self._texto(u"Porta" if ab.tipo == "porta" else u"Janela", meio[0], meio[1], cor)
        topo = self.transf.para_tela((L / 2.0, H))
        self._texto(
            u"Parede {0} vista de dentro do ambiente | {1} m | pé-direito {2} m".format(
                self.cb_vista.SelectedIndex, _fmt(L), _fmt(H)),
            topo[0], topo[1] - 16, (60, 60, 60), 11, True)
        for p in self._pontos_visiveis():
            self._desenhar_ponto(p)
        for cota in v.cotas(self._pontos_do_ambiente(), self.dados.aberturas):
            self._desenhar_cota(cota)

    def _mostrar_selecao(self):
        p = self.sel
        if p is None or self.amb is None:
            self.txt_sel.Text = u"Nenhum"
            self.tb_altura.Text = u""
            return
        self.tb_altura.Text = _fmt(p.altura)
        linhas = [m.NOMES_TIPO[p.tipo], self._nome_familia(p)]
        if p.de_parede:
            r = m.encaixar_na_parede(self.amb, (p.x, p.y), self.ajuste)
            if r is not None:
                info = r[2]
                linhas.append(u"Na parede: {0} m do início e {1} m do fim".format(_fmt(info[2]), _fmt(info[3])))
        else:
            linhas.append(u"Nível: {0}".format(self._nome_nivel(p.nivel_id)))
        if p.existente:
            linhas.append(u"Já no modelo (id {0}){1}".format(
                p.elemento_id, u", alterado: será atualizado" if p.alterado else u""))
        else:
            linhas.append(u"Novo: será criado")
        conflito = self._abertura_do_ponto(p)
        if conflito is not None:
            linhas.append(u"ATENÇÃO: o ponto está sobre {0}.".format(conflito.nome))
        self.txt_sel.Text = u"\n".join(linhas)

    def _contagem(self):
        novos = [p for p in self.pontos if not p.existente]
        alterados = [p for p in self.pontos if p.alterado]
        return novos, alterados, self.excluidos

    def _ha_mudancas(self):
        novos, alterados, excluidos = self._contagem()
        return bool(novos or alterados or excluidos)

    def _atualizar_resumo(self):
        novos, alterados, excluidos = self._contagem()
        if not self.pontos and not excluidos:
            self.txt_resumo.Text = u"Nenhum ponto."
            return
        linhas = []
        for tipo in m.TIPOS:
            n = len([p for p in self.pontos if p.tipo == tipo])
            if n:
                linhas.append(u"{0}: {1}".format(m.NOMES_TIPO[tipo], n))
        ambientes = len(set(p.ambiente_id for p in self.pontos))
        linhas.append(u"Total: {0} ponto(s) em {1} ambiente(s)".format(len(self.pontos), ambientes))
        linhas.append(u"")
        linhas.append(u"Ao aprovar:")
        linhas.append(u"  criar {0} ponto(s) novo(s)".format(len(novos)))
        linhas.append(u"  atualizar {0} ponto(s) existente(s)".format(len(alterados)))
        linhas.append(u"  EXCLUIR {0} ponto(s) do modelo".format(len(excluidos)) if excluidos
                      else u"  excluir 0 ponto(s)")
        por_id = dict((a.id, a) for a in self.dados.ambientes)
        conflitos = len([p for p in self.pontos if self._abertura_do_ponto(p, por_id.get(p.ambiente_id))])
        if conflitos:
            linhas.append(u"ATENÇÃO: {0} ponto(s) sobre porta ou janela (anel laranja).".format(conflitos))
        self.txt_resumo.Text = u"\n".join(linhas)

    def _atualizar_tudo(self):
        self._redesenhar()
        self._mostrar_selecao()
        self._mostrar_minimo()
        self._atualizar_resumo()

    # Eventos: listas -------------------------------------------------------

    def tipo_changed(self, sender, e):
        tipo = self.tipo_atual
        self._carregando = True
        self.cb_familia.Items.Clear()
        opcoes = self.dados.simbolos.get(tipo, [])
        selecionar = -1
        for k, (sid, nome) in enumerate(opcoes):
            self.cb_familia.Items.Add(nome)
            if sid == self.familia_escolhida.get(tipo):
                selecionar = k
        self.cb_familia.SelectedIndex = selecionar
        self._carregando = False
        vis = Visibility.Visible if tipo == "lum_teto" else Visibility.Collapsed
        self.lbl_nivel.Visibility = vis
        self.cb_nivel.Visibility = vis
        if not opcoes:
            self._status(u"Nenhuma família baseada em nível encontrada para {0}.".format(m.NOMES_TIPO[tipo]))
        else:
            self._status(u"")

    def familia_changed(self, sender, e):
        if self._carregando:
            return
        opcoes = self.dados.simbolos.get(self.tipo_atual, [])
        k = self.cb_familia.SelectedIndex
        if 0 <= k < len(opcoes):
            self.familia_escolhida[self.tipo_atual] = opcoes[k][0]

    def ambiente_changed(self, sender, e):
        k = self.lst_ambientes.SelectedIndex
        if k < 0 or self._carregando:
            return
        self.amb = self.dados.ambientes[k]
        self.sel = None
        self.vista = None
        self.segmentos = self.amb.segmentos()
        self._carregando = True
        self.cb_vista.Items.Clear()
        self.cb_vista.Items.Add(u"Planta")
        for n, (a, b, _) in enumerate(self.segmentos):
            self.cb_vista.Items.Add(u"Parede {0} ({1} m)".format(n + 1, _fmt(m.distancia(a, b))))
        self.cb_vista.SelectedIndex = 0
        self._carregando = False
        # Nível do forro sugerido: o nível logo acima do nível do ambiente.
        j = self._indice_nivel_forro(self.amb)
        if j >= 0:
            self.cb_nivel.SelectedIndex = j
        self._carregando = True
        self.cb_tipo_area.SelectedIndex = nbr.TIPOS_AMBIENTE.index(self.amb.tipo_area)
        self._carregando = False
        quadros = [q["nome"] for q in self.dados.quadros if q["ambiente_id"] == self.amb.id]
        self.txt_quadros.Text = u"\n".join(quadros) if quadros else u"Nenhum"
        self._atualizar_tudo()

    def tipo_area_changed(self, sender, e):
        if self._carregando or self.amb is None:
            return
        k = self.cb_tipo_area.SelectedIndex
        if k < 0:
            return
        self.amb.tipo_area = nbr.TIPOS_AMBIENTE[k]
        i = self.lst_ambientes.SelectedIndex
        self._carregando = True
        self.lst_ambientes.Items[i] = self._rotulo_ambiente(self.amb)
        self.lst_ambientes.SelectedIndex = i
        self._carregando = False
        self._mostrar_minimo()

    # Eventos: modo NBR 5410 ------------------------------------------------

    def _mostrar_minimo(self):
        """Compara o que o ambiente tem com o mínimo da norma."""
        if self.amb is None:
            self.txt_nbr.Text = u""
            return
        tomadas, luzes = nbr.minimos(self.amb, self.amb.tipo_area)
        pts = self._pontos_do_ambiente()
        tem_t = len([p for p in pts if p.tipo == "tomada"])
        tem_l = len([p for p in pts if p.tipo == "lum_teto"])
        self.txt_nbr.Text = u"Área {0} m² | perímetro {1} m\nTomadas: {2} de {3}\nLuz no teto: {4} de {5}".format(
            _fmt(nbr.area(self.amb)), _fmt(nbr.perimetro(self.amb)), tem_t, tomadas, tem_l, luzes)
        falta = tem_t < tomadas or tem_l < luzes
        self.txt_nbr.Foreground = _pincel((176, 64, 0) if falta else (30, 120, 50))

    def _sugerir(self, amb):
        """Completa o ambiente até o mínimo da norma.

        Sugestões anteriores em que o usuário não mexeu são refeitas (ex.: o tipo
        do ambiente mudou). Pontos do modelo, inseridos à mão ou ajustados ficam
        como estão e contam para o mínimo.
        Retorna (tomadas criadas, luzes criadas, tomadas sem espaço, luz sem nível).
        """
        self.pontos = [p for p in self.pontos if not (p.ambiente_id == amb.id and p.sugestao_intacta)]
        meus = [p for p in self.pontos if p.ambiente_id == amb.id]
        tomadas = [p for p in meus if p.tipo == "tomada"]
        outros = [p for p in meus if p.de_parede and p.tipo != "tomada"]
        min_tomadas, min_luzes = nbr.minimos(amb, amb.tipo_area)
        novos = []

        faltam = max(0, min_tomadas - len(tomadas))
        simbolo = self.familia_escolhida.get("tomada")
        if faltam and simbolo is not None:
            chave = self.alturas_nbr.get(amb.tipo_area, "baixo")
            altura = float(self.alturas.get(chave, 0.30))
            for x, y, rot in nbr.posicoes_tomadas(
                    amb, faltam, altura, self.dados.aberturas, tomadas, outros, self.ajuste):
                novos.append(m.Ponto("tomada", x, y, altura, amb.id, simbolo, amb.nivel_id, rot))
        n_tomadas = len(novos)

        sem_nivel = False
        simbolo = self.familia_escolhida.get("lum_teto")
        if simbolo is not None and len([p for p in meus if p.tipo == "lum_teto"]) < min_luzes:
            j = self.cb_nivel.SelectedIndex if amb is self.amb else self._indice_nivel_forro(amb)
            nivel = self.dados.niveis[j][0] if 0 <= j < len(self.dados.niveis) else amb.nivel_id
            if nivel == amb.nivel_id:
                sem_nivel = True  # a luz ficaria no piso
            else:
                x, y = nbr.centro(amb)
                novos.append(m.Ponto("lum_teto", x, y, 0.0, amb.id, simbolo, nivel))
        for p in novos:
            p.marcar_sugestao()
        self.pontos.extend(novos)
        return n_tomadas, len(novos) - n_tomadas, faltam - n_tomadas, sem_nivel

    def _sugerir_em(self, ambientes):
        tomadas = luzes = sem_espaco = sem_nivel = 0
        for amb in ambientes:
            t, l, e, n = self._sugerir(amb)
            tomadas += t
            luzes += l
            sem_espaco += e
            sem_nivel += 1 if n else 0
        if self.sel is not None and self.sel not in self.pontos:
            self.sel = None
        self._atualizar_tudo()
        texto = u"NBR 5410: sugeridas {0} tomada(s) e {1} luz(es) em {2} ambiente(s).".format(
            tomadas, luzes, len(ambientes))
        if self.familia_escolhida.get("tomada") is None or self.familia_escolhida.get("lum_teto") is None:
            texto += u" Falta família baseada em nível para tomada ou luminária de teto."
        elif sem_espaco:
            texto += u" {0} tomada(s) não couberam no contorno livre.".format(sem_espaco)
        if sem_nivel:
            texto += u" {0} ambiente(s) ficaram sem luz: não há nível de forro acima deles.".format(sem_nivel)
        texto += u" Confira bancadas, lavatórios, box e trechos sem parede."
        self._status(texto)

    def sugerir_ambiente_click(self, sender, e):
        if self.amb is not None:
            self._sugerir_em([self.amb])

    def sugerir_todos_click(self, sender, e):
        self._sugerir_em(self.dados.ambientes)

    # Eventos: planta -------------------------------------------------------

    def vista_changed(self, sender, e):
        if self._carregando or self.amb is None:
            return
        k = self.cb_vista.SelectedIndex
        if 1 <= k <= len(self.segmentos):
            a, b, loop = self.segmentos[k - 1]
            self.vista = m.VistaParede(self.amb, a, b, loop, self._pe_direito())
            self._status(u"Vista da parede {0}: clique para inserir na altura desejada; arraste para mover e mudar a altura.".format(k))
        else:
            self.vista = None
            self._status(u"")
        if self.sel is not None and self.vista is not None and not self.vista.contem(self.sel):
            self.sel = None
        self._atualizar_tudo()

    def canvas_size(self, sender, e):
        self._redesenhar()

    def canvas_down(self, sender, e):
        if self.amb is None or self.transf is None:
            return
        pos = e.GetPosition(self.canvas)
        s = (pos.X, pos.Y)
        if self.editor is not None:
            self._fechar_editor()
        alvo = self._cota_na_tela(s)
        if alvo is not None:
            self._abrir_editor(*alvo)
            e.Handled = True
            return
        if self.vista is None:
            for cx, cy, k in self.rotulos_parede:
                if (cx - s[0]) ** 2 + (cy - s[1]) ** 2 <= TOL_CLIQUE ** 2:
                    self.cb_vista.SelectedIndex = k + 1
                    return
        p = self._ponto_na_tela(s)
        if p is not None:
            self.sel = p
            self.arrastando = True
            self._inicio_arrasto = s  # só move depois de alguns pixels (clique simples não altera)
            self.canvas.CaptureMouse()
        elif self.vista is None:
            self.sel = self._novo_ponto(self.transf.para_planta(s))
        elif self.tipo_atual not in m.TIPOS_PAREDE:
            self._status(u"Luminária de teto se insere pela planta.")
            return
        else:
            sv, z = self.transf.para_planta(s)
            novo = self._novo_ponto(self.vista.ponto_de(sv))
            if novo is not None:
                self._por_na_parede(novo, sv)
                novo.altura = self._altura_arrastada(z)
            self.sel = novo
        self._atualizar_tudo()

    def canvas_move(self, sender, e):
        if not self.arrastando or self.sel is None:
            return
        pos = e.GetPosition(self.canvas)
        ini = getattr(self, "_inicio_arrasto", None)
        if ini is not None:
            if (pos.X - ini[0]) ** 2 + (pos.Y - ini[1]) ** 2 < 9:
                return
            self._inicio_arrasto = None
        xy = self.transf.para_planta((pos.X, pos.Y))
        if self.vista is None:
            self._mover(self.sel, xy)
        else:
            self._por_na_parede(self.sel, xy[0])
            self.sel.altura = self._altura_arrastada(xy[1])
        self._redesenhar()
        self._mostrar_selecao()

    def canvas_up(self, sender, e):
        if self.arrastando:
            self.arrastando = False
            self.canvas.ReleaseMouseCapture()

    # Eventos: painel do ponto ----------------------------------------------

    def aplicar_click(self, sender, e):
        p = self.sel
        if p is None:
            return
        try:
            h = _num(self.tb_altura.Text)
        except ValueError:
            self._status(u"Altura inválida. Use números, ex.: 1,10")
            return
        p.altura = h
        self._status(u"")
        self._atualizar_tudo()

    def _definir_altura(self, chave):
        if self.sel is None:
            return
        self.sel.altura = float(self.alturas.get(chave, self.sel.altura))
        self._atualizar_tudo()

    def baixo_click(self, sender, e):
        self._definir_altura("baixo")

    def medio_click(self, sender, e):
        self._definir_altura("medio")

    def alto_click(self, sender, e):
        self._definir_altura("alto")

    def excluir_click(self, sender, e):
        if self.sel is not None and self.sel in self.pontos:
            self.pontos.remove(self.sel)
            if self.sel.existente:
                self.excluidos.append(self.sel)
                self._status(u"Ponto existente marcado para exclusão; só sai do modelo ao aprovar.")
            self.sel = None
            self._atualizar_tudo()

    # Eventos: botões finais ------------------------------------------------

    def aprovar_click(self, sender, e):
        if not self._ha_mudancas():
            self._status(u"Nada para criar, alterar ou excluir.")
            return
        confirmar = forms.alert(
            u"Aplicar as mudanças no Revit?",
            sub_msg=self.txt_resumo.Text,
            yes=True,
            no=True,
            title=u"EngTools | Pontos",
        )
        if confirmar:
            self.aprovado = True
            self.Close()

    def cancelar_click(self, sender, e):
        if self._ha_mudancas():
            sair = forms.alert(
                u"Descartar as mudanças feitas na pré-visualização?",
                yes=True,
                no=True,
                title=u"EngTools | Pontos",
            )
            if not sair:
                return
        self.Close()
