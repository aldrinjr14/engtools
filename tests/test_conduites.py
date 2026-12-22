# -*- coding: utf-8 -*-
"""Testes do traçado dos conduítes (rodam fora do Revit)."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "EngTools.extension", "lib"))

from engtools.eletrica import conduites as c  # noqa: E402
from engtools.eletrica import modelo as m  # noqa: E402

SALA = m.Ambiente(1, u"Sala", u"01", 10, u"Térreo", [[(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)]], 2.8)
RAIO = 0.114
FORRO = 2.8


def caixa(id, x, y, z, rot=0.0, tipo="tomada"):
    """Caixa 4x2: saídas em cima, embaixo, dos lados e no fundo."""
    lado = (math.cos(rot), math.sin(rot))
    fundo = (math.sin(rot), -math.cos(rot))
    con = [c.Conector((id, 0), (x, y, z + 0.05), (0, 0, 1)), c.Conector((id, 1), (x, y, z - 0.05), (0, 0, -1)),
           c.Conector((id, 2), (x + lado[0] * 0.03, y + lado[1] * 0.03, z), (lado[0], lado[1], 0)),
           c.Conector((id, 3), (x - lado[0] * 0.03, y - lado[1] * 0.03, z), (-lado[0], -lado[1], 0)),
           c.Conector((id, 4), (x + fundo[0] * 0.03, y + fundo[1] * 0.03, z), (fundo[0], fundo[1], 0))]
    return c.Elemento(id, tipo, u"Caixa {0}".format(id), (x, y, z), SALA, rot, con)


def octogonal(id, x, y, z=2.8):
    """Caixa de laje: quatro saídas laterais."""
    con = [c.Conector((id, k), (x + 0.05 * dx, y + 0.05 * dy, z + 0.04), (dx, dy, 0))
           for k, (dx, dy) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1)))]
    return c.Elemento(id, "lum_teto", u"Luz {0}".format(id), (x, y, z), SALA, 0.0, con)


class Base(unittest.TestCase):
    def ligar(self, a, b, meio, medida=None, aberturas=(), so90=False, ambientes=(SALA,)):
        lig = c.Ligacao(a, b, meio, raio=RAIO, medida=medida, so90=so90)
        c.recalcular([lig], 0.0, FORRO, 0.05, aberturas, c.Paredes(ambientes, aberturas, 0.0))
        return lig

    def conferir(self, lig):
        """Sai e entra alinhado com os conectores e respeita as curvas."""
        self.assertIsNone(lig.erro)
        pts = lig.rota.pontos
        self.assertTrue(c.tracado_valido(pts, RAIO))
        self.assertEqual(pts[0], lig.rota.inicio.pos)
        self.assertEqual(pts[-1], lig.rota.fim.pos)
        self.assertLess(c._angulo(c._direcao(pts[0], pts[1]), lig.rota.inicio.direcao), 0.3)
        self.assertLess(c._angulo(c._direcao(pts[-1], pts[-2]), lig.rota.fim.direcao), 0.3)


class TestForro(Base):
    def test_tomada_sobe_e_vai_reto_ate_a_luz(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), octogonal(2, 1.0, 2.0), "forro")
        self.conferir(lig)
        self.assertEqual(lig.rota.inicio.direcao, (0, 0, 1))
        self.assertEqual(lig.rota.curvas, 1)
        self.assertAlmostEqual(lig.rota.cota, 2.84)  # altura do conector da luz

    def test_luz_em_diagonal_sai_alinhada_ao_conector(self):
        self.conferir(self.ligar(caixa(1, 1.0, 0.0, 0.3), octogonal(2, 2.5, 2.0), "forro"))

    def test_duas_luzes_alinhadas_sem_curva(self):
        lig = self.ligar(octogonal(1, 1.0, 2.0), octogonal(2, 4.0, 2.0), "forro")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 0)
        self.assertAlmostEqual(lig.rota.comprimento, 2.9)

    def test_varios_angulos(self):
        for g in range(0, 360, 7):
            x, y = 2.5 + 2 * math.cos(math.radians(g)), 2 + 2 * math.sin(math.radians(g))
            self.conferir(self.ligar(octogonal(1, 2.5, 2.0), octogonal(2, x, y), "forro"))
            self.conferir(self.ligar(caixa(3, x, y, 1.1, math.radians(g)), octogonal(1, 2.5, 2.0), "forro"))

    def test_altura_digitada(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 4.0, 0.0, 0.3), "forro", 2.6)
        self.conferir(lig)
        self.assertAlmostEqual(lig.rota.cota, 2.6)


class TestPiso(Base):
    def test_desce_e_volta(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 4.0, 0.3, math.pi), "piso")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 2)
        self.assertAlmostEqual(lig.rota.cota, -0.05)
        self.assertEqual(lig.avisos, [])

    def test_profundidade_digitada(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 0.3), "piso", 0.1)
        self.assertAlmostEqual(lig.rota.cota, -0.1)

    def test_luz_de_teto_nao_vai_pelo_piso(self):
        self.assertIsNotNone(self.ligar(caixa(1, 1.0, 0.0, 0.3), octogonal(2, 2.0, 2.0), "piso").erro)


class TestParede(Base):
    def test_mesma_altura_vai_direto(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 0.3), "parede")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 0)

    def test_um_acima_do_outro(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 1.0, 0.0, 1.1), "parede")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 0)
        self.assertAlmostEqual(lig.rota.comprimento, 0.7)

    def test_alturas_diferentes_com_uma_curva(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 1.1), "parede")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 1)
        for p in lig.rota.pontos:
            self.assertAlmostEqual(p[1], 0.0)  # não sai da parede

    def test_altura_digitada(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 0.3), "parede", 1.5)
        self.conferir(lig)
        self.assertAlmostEqual(lig.rota.cota, 1.5)

    def na_parede(self, lig, ambientes=(SALA,)):
        """Todo o caminho fica a menos de 5 cm do contorno, sem cortar pelo ambiente."""
        for p, q in zip(lig.rota.pontos, lig.rota.pontos[1:]):
            for k in range(21):
                x, y = p[0] + (q[0] - p[0]) * k / 20.0, p[1] + (q[1] - p[1]) * k / 20.0
                self.assertLess(min(m.distancia_ao_contorno(a, (x, y)) for a in ambientes), 0.05)

    def test_paredes_diferentes_vira_no_canto(self):
        lig = self.ligar(caixa(1, 3.0, 0.0, 0.3), caixa(2, 5.0, 2.0, 0.3, math.pi / 2), "parede")
        self.conferir(lig)
        self.na_parede(lig)
        self.assertEqual(lig.rota.curvas, 1)
        self.assertAlmostEqual(lig.rota.comprimento, 4.0 - 0.06)

    def test_paredes_opostas_e_alturas_diferentes(self):
        for so90 in (False, True):
            lig = self.ligar(caixa(1, 4.0, 0.0, 0.3), caixa(2, 4.0, 4.0, 1.1, math.pi), "parede", so90=so90)
            self.conferir(lig)
            self.na_parede(lig)

    def test_conectores_dentro_da_parede(self):
        """Caixa embutida 4 cm: o conduíte segue paralelo, na profundidade da caixa."""
        a, b = caixa(1, 3.0, 0.0, 0.3), caixa(2, 5.0, 2.0, 0.3, math.pi / 2)
        for con in a.conectores:
            con.pos = (con.pos[0], con.pos[1] - 0.04, con.pos[2])
        for con in b.conectores:
            con.pos = (con.pos[0] + 0.04, con.pos[1], con.pos[2])
        lig = self.ligar(a, b, "parede", so90=True)
        self.conferir(lig)
        self.assertAlmostEqual(lig.rota.pontos[1][0], 5.04)
        self.assertAlmostEqual(lig.rota.pontos[1][1], -0.04)

    def test_passa_para_o_ambiente_vizinho(self):
        coz = m.Ambiente(2, u"Cozinha", u"02", 10, u"T", [[(5.0, 1.0), (8.0, 1.0), (8.0, 4.0), (5.0, 4.0)]], 2.8)
        b = caixa(2, 7.0, 1.0, 0.3)
        lig = self.ligar(caixa(1, 3.0, 0.0, 0.3), b, "parede", ambientes=(SALA, coz))
        self.conferir(lig)
        self.na_parede(lig, (SALA, coz))

    def test_ambientes_sem_parede_em_comum(self):
        longe = m.Ambiente(2, u"X", u"02", 10, u"T", [[(9.0, 0.0), (12.0, 0.0), (12.0, 4.0), (9.0, 4.0)]], 2.8)
        lig = self.ligar(caixa(1, 3.0, 0.0, 0.3), caixa(2, 10.0, 0.0, 0.3), "parede", ambientes=(SALA, longe))
        self.assertIsNotNone(lig.erro)

    def test_contorna_a_porta(self):
        porta = m.Abertura("porta", (2.0, -0.07), (1.0, 0.0), 0.8, 0.0, 2.1, u"Porta", 0.0)
        a, b = caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 0.3)
        lig = self.ligar(a, b, "parede", None, [porta])
        self.conferir(lig)
        self.assertEqual(lig.avisos, [])
        self.assertAlmostEqual(lig.rota.cota, 2.2)  # por cima da porta
        self.assertEqual(len(self.ligar(a, b, "parede", 1.0, [porta]).avisos), 0)  # dá a volta na sala
        self.assertEqual(self.ligar(a, b, "piso", None, [porta]).avisos, [])
        porta.cota = 3.0  # porta do andar de cima não conta
        self.assertAlmostEqual(self.ligar(a, b, "parede", None, [porta]).rota.cota, 0.3)


class TestVista(Base):
    def setUp(self):
        self.sul = m.VistaParede(SALA, (0.0, 0.0), (5.0, 0.0), 0, 2.8)    # vista espelhada: s = 5 - x
        self.leste = m.VistaParede(SALA, (5.0, 0.0), (5.0, 4.0), 0, 2.8)

    def test_conduite_da_parede_aparece_inteiro(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), caixa(2, 3.0, 0.0, 0.3), "parede", 1.5)
        trechos = c.na_vista(lig.rota.pontos, self.sul, 0.0)
        self.assertAlmostEqual(sum(m.distancia(p, q) for p, q in trechos), lig.rota.comprimento)
        self.assertAlmostEqual(trechos[0][0][0], 4.0)
        self.assertAlmostEqual(max(h for t in trechos for _, h in t), 1.5)

    def test_vira_o_canto(self):
        """Cada vista mostra a sua parte, até o canto."""
        lig = self.ligar(caixa(1, 3.0, 0.0, 0.3), caixa(2, 5.0, 2.0, 0.3, math.pi / 2), "parede")
        for vista in (self.sul, self.leste):
            maior = max(m.distancia(p, q) for p, q in c.na_vista(lig.rota.pontos, vista, 0.0))
            self.assertGreater(maior, 1.9)
            self.assertLess(maior, 2.05)

    def test_forro_mostra_so_a_subida(self):
        lig = self.ligar(caixa(1, 1.0, 0.0, 0.3), octogonal(2, 1.0, 2.0), "forro")
        trechos = c.na_vista(lig.rota.pontos, self.sul, 0.0)
        self.assertAlmostEqual(m.distancia(*trechos[0]), 2.84 - 0.35)
        self.assertLess(sum(m.distancia(p, q) for p, q in trechos[1:]), 0.01)
        self.assertEqual(c.na_vista(lig.rota.pontos, self.leste, 0.0), [])

    def test_altura_relativa_ao_piso(self):
        trecho = c.na_vista([(1.0, 0.0, 3.3), (1.0, 0.0, 5.0)], self.sul, 3.0)[0]
        self.assertAlmostEqual(trecho[0][1], 0.3)

    def test_elementos_da_parede(self):
        self.assertTrue(c.elemento_na_vista(caixa(1, 1.0, 0.0, 0.3), self.sul))
        self.assertFalse(c.elemento_na_vista(caixa(1, 1.0, 0.0, 0.3), self.leste))
        self.assertFalse(c.elemento_na_vista(octogonal(1, 1.0, 0.1), self.sul))


class TestRigido(Base):
    def test_so_curvas_de_90(self):
        for g in range(0, 360, 15):
            x, y = 2.5 + 2 * math.cos(math.radians(g)), 2 + 1.7 * math.sin(math.radians(g))
            for a, b in ((octogonal(1, 2.5, 2.0), octogonal(2, x, y)),
                         (caixa(3, x, y, 0.3), octogonal(1, 2.5, 2.0)),
                         (caixa(3, x, y, 0.3), caixa(4, 2.5, 2.0, 0.3))):
                for meio in ("forro", "piso"):
                    if meio == "piso" and "lum_teto" in (a.tipo, b.tipo):
                        continue
                    lig = self.ligar(a, b, meio, so90=True)
                    self.assertIsNone(lig.erro, (g, meio))
                    self.assertTrue(c.tracado_valido(lig.rota.pontos, RAIO, True))

    def test_palpite_pelo_nome(self):
        self.assertTrue(c.parece_rigido(u"Conduite com conexões : Eletroduto Rígido Condulete PVC"))
        self.assertFalse(c.parece_rigido(u"Eletroduto Corrugado Flexível"))


class TestConectores(Base):
    def test_nao_repete_conector(self):
        luz = octogonal(1, 2.5, 2.0)
        ligs = [c.Ligacao(luz, octogonal(k, x, y), "forro", raio=RAIO)
                for k, x, y in ((2, 4.5, 2.0), (3, 2.5, 4.0), (4, 0.5, 2.0))]
        c.recalcular(ligs, 0.0, FORRO, 0.05)
        for lig in ligs:
            self.conferir(lig)
        self.assertEqual(len(set(lig.rota.inicio.chave for lig in ligs)), 3)

    def test_sem_saida_livre_daquele_lado(self):
        luz = octogonal(1, 0.5, 2.0)
        ligs = [c.Ligacao(luz, octogonal(k, 4.5, y), "forro", raio=RAIO)
                for k, y in ((2, 2.0), (3, 2.5), (4, 3.0), (5, 3.5), (6, 1.0))]
        c.recalcular(ligs, 0.0, FORRO, 0.05)
        for lig in ligs:
            self.conferir(lig)
            self.assertEqual(lig.rota.inicio.chave is None, any(u"nenhum conector livre" in a for a in lig.avisos))
        self.assertTrue(any(lig.rota.inicio.chave is None for lig in ligs))
        reais = [lig.rota.inicio.chave for lig in ligs if lig.rota.inicio.chave]
        self.assertEqual(len(reais), len(set(reais)))

    def test_piso_nunca_passa_no_ar(self):
        for h in (0.05, 0.15, 0.3, 1.1):
            lig = self.ligar(caixa(1, 1.0, 0.0, h), caixa(2, 3.0, 0.0, h), "piso")
            if lig.rota:
                self.assertLessEqual(lig.rota.cota, -0.03)

    def test_sem_conector_termina_no_ponto_com_aviso(self):
        a = c.Elemento(1, "tomada", u"A", (1.0, 0.0, 0.3), SALA)
        b = c.Elemento(2, "lum_teto", u"B", (2.0, 2.0, 2.8), SALA)
        lig = self.ligar(a, b, "forro")
        self.conferir(lig)
        self.assertEqual(lig.rota.curvas, 1)
        self.assertEqual(len(lig.avisos), 2)

    def test_face_do_quadro_aceita_varios(self):
        face = c.Conector((9, 0), (0.0, 2.0, 1.8), (0, 0, 1), True, True)
        quadro = c.Elemento(9, "quadro", u"QD", (0.0, 2.0, 1.5), SALA, 0.0, [face])
        ligs = [c.Ligacao(quadro, octogonal(k, 2.0, k), "forro", raio=RAIO) for k in (1, 2, 3)]
        c.recalcular(ligs, 0.0, FORRO, 0.05)
        for lig in ligs:
            self.conferir(lig)
            self.assertIs(lig.rota.inicio, face)

    def test_nao_sai_pelo_fundo_se_houver_opcao(self):
        for x, y, rot in ((2.0, 0.0, 0.0), (5.0, 2.0, math.pi / 2)):
            lig = self.ligar(caixa(1, x, y, 2.7, rot), octogonal(2, 2.0, 2.0), "forro")
            self.assertNotEqual(lig.rota.inicio.chave, (1, 4))


class TestUnidades(unittest.TestCase):
    def test_polegadas(self):
        self.assertAlmostEqual(c.polegadas("3/4"), 0.01905)
        self.assertAlmostEqual(c.polegadas('1 1/4"'), 0.03175)


if __name__ == "__main__":
    unittest.main()
