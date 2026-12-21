# -*- coding: utf-8 -*-
"""Testes da geometria e da classificação (rodam fora do Revit).

Rodar na raiz do repositório:  python -m unittest discover tests
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "EngTools.extension", "lib"))

from engtools.eletrica import modelo as m  # noqa: E402

QUADRADO = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]  # anti-horário, 4 x 3 m
TERMOS = {
    "molhada": [u"BWC", u"WC", u"Cozinha", u"Á. Serviço"],
    "seca": [u"Quarto", u"Sala", u"Escritório"],
}


def amb(loops):
    return m.Ambiente(1, u"Sala", u"01", 10, u"Térreo", loops)


class TestGeometria(unittest.TestCase):
    def test_area_assinada(self):
        self.assertAlmostEqual(m.area_assinada(QUADRADO), 12.0)
        self.assertAlmostEqual(m.area_assinada(list(reversed(QUADRADO))), -12.0)

    def test_projecao_limita_ao_segmento(self):
        q, t, d = m.projetar_no_segmento((6.0, 1.0), (0.0, 0.0), (4.0, 0.0))
        self.assertEqual(q, (4.0, 0.0))
        self.assertEqual(t, 1.0)

    def test_encaixe_na_parede_mais_proxima(self):
        q, rot, info = m.encaixar_na_parede(amb([QUADRADO]), (1.0, 0.4))
        self.assertAlmostEqual(q[0], 1.0)
        self.assertAlmostEqual(q[1], 0.0)
        self.assertAlmostEqual(info[2], 1.0)  # distância ao início da parede
        self.assertAlmostEqual(info[3], 3.0)  # distância ao fim

    def test_normal_aponta_para_dentro_nos_dois_sentidos(self):
        for loop in (QUADRADO, list(reversed(QUADRADO))):
            a = amb([loop])
            q, rot, info = m.encaixar_na_parede(a, (2.0, 0.2))  # parede de baixo
            # Y local da família deve apontar para +Y (para dentro da sala)
            self.assertAlmostEqual(math.cos(rot + math.pi / 2), 0.0, places=6)
            self.assertAlmostEqual(math.sin(rot + math.pi / 2), 1.0, places=6)

    def test_normal_em_furo_aponta_para_fora_do_furo(self):
        pilar = [(1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (2.0, 1.0)]  # horário
        a = amb([QUADRADO, pilar])
        q, rot, info = m.encaixar_na_parede(a, (1.5, 0.95))  # perto da face de baixo do pilar
        self.assertAlmostEqual(q[1], 1.0)
        # Interior do ambiente fica abaixo do pilar: Y local aponta para -Y
        self.assertAlmostEqual(math.sin(rot + math.pi / 2), -1.0, places=6)

    def test_transformacao_ida_e_volta(self):
        t = m.Transformacao((0.0, 0.0, 4.0, 3.0), 800, 600)
        for p in [(0.0, 0.0), (4.0, 3.0), (1.3, 2.2)]:
            back = t.para_planta(t.para_tela(p))
            self.assertAlmostEqual(back[0], p[0])
            self.assertAlmostEqual(back[1], p[1])
        # Y invertido: ponto mais alto da planta fica mais acima na tela
        self.assertLess(t.para_tela((0, 3.0))[1], t.para_tela((0, 0.0))[1])


class TestClassificacao(unittest.TestCase):
    def test_molhadas(self):
        for nome in [u"BWC", u"BWC Suíte", u"Cozinha", u"A. SERVIÇO", u"á. serviço", u"WC"]:
            self.assertEqual(m.classificar_ambiente(nome, TERMOS), "molhada", nome)

    def test_secas(self):
        for nome in [u"Quarto 01", u"Sala de Estar", u"ESCRITÓRIO"]:
            self.assertEqual(m.classificar_ambiente(nome, TERMOS), "seca", nome)

    def test_sem_casamento(self):
        self.assertIsNone(m.classificar_ambiente(u"Garagem", TERMOS))
        self.assertIsNone(m.classificar_ambiente(u"", TERMOS))

    def test_wc_nao_casa_dentro_de_outra_palavra(self):
        self.assertIsNone(m.classificar_ambiente(u"Bwcx", TERMOS))


if __name__ == "__main__":
    unittest.main()
