import importlib.util
import contextlib
import io
import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('GITHUB_TOKEN', 'test')
os.environ.setdefault('GITHUB_REPOSITORY', 'franco734/aos-catalogue')
spec = importlib.util.spec_from_file_location('publier', '.github/scripts/publier_oracle.py')
publier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publier)


class PublicationTest(unittest.TestCase):
    def test_selection_unique_approuvee(self):
        issue = {'state': 'open', 'labels': [{'name': 'approuve-oracle'}]}
        with patch.dict(os.environ, {'ORACLE_ISSUE': '7'}), patch.object(publier, 'requete', return_value=issue) as req:
            self.assertEqual(publier.lister_issues_approuvees(), [issue])
            self.assertTrue(req.call_args.args[0].endswith('/issues/7'))

    def test_refus_sans_selection_ou_non_approuve(self):
        with patch.dict(os.environ, {'ORACLE_ISSUE': '7'}), patch.object(publier, 'requete', return_value={'state': 'open', 'labels': []}):
            with self.assertRaises(ValueError): publier.lister_issues_approuvees()
        for valeur in ('', '1/../../2', '0'):
            with patch.dict(os.environ, {'ORACLE_ISSUE': valeur}):
                with self.assertRaises(ValueError): publier.lister_issues_approuvees()

    def test_contenu_et_longueur(self):
        data = {'question_exemple':'Q', 'reponse':'R', 'extrait_regle':'X', 'sources':['Source']}
        self.assertIsNone(publier.refus_eventuel(data))
        for champ in ('question_exemple', 'reponse', 'extrait_regle', 'sources'):
            with self.subTest(champ=champ):
                self.assertIsNotNone(publier.refus_eventuel({**data, champ: '' if champ != 'sources' else []}))
        self.assertIsNotNone(publier.refus_eventuel({**data, 'extrait_regle':'x' * 4001}))

    def test_doublon_accents_et_ponctuation(self):
        self.assertEqual(publier.question_normalisee('Tirer après retraite ?'), publier.question_normalisee('tirer apres retraite !'))

    def test_publication_ne_ferme_pas_si_push_echoue(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Q", "reponse":"R", "extrait_regle":"E", "sources":["S"]} -->'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles': []}), encoding='utf-8')
            def commande(args, **kwargs):
                if args[:2] == ['git', 'push']:
                    raise RuntimeError('push refusé')
                return SimpleNamespace(returncode=0)
            with patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run', side_effect=commande):
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError): publier.main()
                fermer.assert_not_called()

    def test_doublon_ne_publie_pas_et_ne_ferme_pas(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Tirer après retraite ?", "reponse":"R", "extrait_regle":"E", "sources":["S"]} -->'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles': [{'id': 'existant', 'question_exemple': 'tirer apres retraite !'}]}), encoding='utf-8')
            with patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run') as commande:
                with contextlib.redirect_stdout(io.StringIO()): publier.main()
                fermer.assert_not_called()
                commande.assert_not_called()


if __name__ == '__main__': unittest.main()
