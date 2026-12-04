import importlib.util
import contextlib
import io
import os
import json
import tempfile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('GITHUB_TOKEN', 'test')
os.environ.setdefault('GITHUB_REPOSITORY', 'franco734/aos-catalogue')
sys.path.insert(0, '.github/scripts')
spec = importlib.util.spec_from_file_location('publier', '.github/scripts/publier_oracle.py')
publier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publier)


class PublicationTest(unittest.TestCase):
    def test_traces_publiees_correspondent_aux_sources(self):
        from oracle_traces import creer_trace
        data = json.loads(Path('catalogue.json').read_text(encoding='utf-8'))
        for fiche in data['oracleRegles']:
            trace = fiche.get('trace_validation')
            self.assertIsNotNone(trace, fiche['id'])
            self.assertEqual(trace, creer_trace(data['reglesCorpus'], list(trace['sources'])))

    def test_trace_reference_et_source_absente(self):
        from oracle_traces import creer_trace
        source = {'id':'a', 'categorie':'regle_generale', 'document':'', 'section':'', 'titre':'', 'texte':'texte'}
        trace = creer_trace([source], ['a'])
        self.assertEqual(trace['sources']['a'], '6e60824ae714e8258d5989d899afbaa68d1ba727c52790b4ca6b9695a657d705')
        with self.assertRaises(KeyError): creer_trace([source], ['absent'])
        with self.assertRaises(ValueError): creer_trace([source, source], ['a'])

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
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Q", "reponse":"R", "extrait_regle":"texte", "sources":["S"]} -->'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles': [], 'reglesCorpus': [{'id':'regle', 'categorie':'regle_generale', 'document':'doc', 'section':'1', 'titre':'titre', 'texte':'texte'}]}), encoding='utf-8')
            def commande(args, **kwargs):
                if args[:2] == ['git', 'push']:
                    raise RuntimeError('push refusé')
                return SimpleNamespace(returncode=0)
            with patch.dict(os.environ, {'ORACLE_SOURCES': 'regle'}), \
                 patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run', side_effect=commande):
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError): publier.main()
                fermer.assert_not_called()

    def test_doublon_ne_publie_pas_et_ne_ferme_pas(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Tirer après retraite ?", "reponse":"R", "extrait_regle":"texte", "sources":["S"]} -->'}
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

    def test_revalidation_conserve_ancienne_reponse(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Question ?", "reponse":"Nouvelle", "extrait_regle":"texte", "sources":["S"], "remplace_id":"q"} -->'}
        ancien = {'id':'q', 'categorie':'charge', 'question_exemple':'Question ?', 'reponse':'Ancienne', 'mots_cles':['synonyme']}
        source = {'id':'r', 'categorie':'regle_generale', 'document':'doc', 'section':'1', 'titre':'titre', 'texte':'texte'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles':[ancien], 'reglesCorpus':[source]}), encoding='utf-8')
            with patch.dict(os.environ, {'ORACLE_SOURCES':'r', 'ORACLE_REMPLACER':'q'}), \
                 patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run', return_value=SimpleNamespace(returncode=0)), \
                 contextlib.redirect_stdout(io.StringIO()):
                publier.main()
                fermer.assert_called_once_with(5)
            fiche = json.loads(fichier.read_text(encoding='utf-8'))['oracleRegles'][0]
            self.assertEqual(fiche['reponse'], 'Nouvelle')
            self.assertEqual(fiche['historique_validations'][0], ancien)
            self.assertIn('synonyme', fiche['mots_cles'])
            self.assertIn('r', fiche['trace_validation']['sources'])

    def test_remplacement_non_confirme_ne_publie_pas(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Question ?", "reponse":"R", "extrait_regle":"texte", "sources":["S"], "remplace_id":"q"} -->'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles':[{'id':'q', 'question_exemple':'Question ?'}], 'reglesCorpus':[]}), encoding='utf-8')
            with patch.dict(os.environ, {'ORACLE_REMPLACER':'', 'ORACLE_SOURCES':''}), \
                 patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run') as commande, \
                 contextlib.redirect_stdout(io.StringIO()):
                publier.main()
                fermer.assert_not_called()
                commande.assert_not_called()

    def test_historique_invalide_bloque_sans_perte(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Question ?", "reponse":"R", "extrait_regle":"texte", "sources":["S"], "remplace_id":"q"} -->'}
        ancien = {'id':'q', 'question_exemple':'Question ?', 'historique_validations':'invalide'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles':[ancien], 'reglesCorpus':[]}), encoding='utf-8')
            with patch.dict(os.environ, {'ORACLE_REMPLACER':'q', 'ORACLE_SOURCES':''}), \
                 patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run') as commande, \
                 contextlib.redirect_stdout(io.StringIO()):
                publier.main()
                fermer.assert_not_called()
                commande.assert_not_called()
            self.assertEqual(json.loads(fichier.read_text(encoding='utf-8'))['oracleRegles'][0], ancien)

    def test_citation_non_presente_dans_source_bloque(self):
        issue = {'number': 5, 'body': '<!-- ORACLE_DATA {"question_exemple":"Q", "reponse":"R", "extrait_regle":"invention", "sources":["S"]} -->'}
        source = {'id':'r', 'categorie':'regle_generale', 'document':'doc', 'section':'1', 'titre':'titre', 'texte':'texte'}
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as temp:
            fichier = Path(temp) / 'catalogue.json'
            fichier.write_text(json.dumps({'oracleRegles':[], 'reglesCorpus':[source]}), encoding='utf-8')
            with patch.dict(os.environ, {'ORACLE_SOURCES':'r', 'ORACLE_REMPLACER':''}), \
                 patch.object(publier, 'FICHIER_CATALOGUE', str(fichier)), \
                 patch.object(publier, 'lister_issues_approuvees', return_value=[issue]), \
                 patch.object(publier, 'fermer_issue') as fermer, \
                 patch.object(publier.subprocess, 'run') as commande, \
                 contextlib.redirect_stdout(io.StringIO()):
                publier.main()
                fermer.assert_not_called()
                commande.assert_not_called()


if __name__ == '__main__': unittest.main()
