import importlib.util
import os
import unittest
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


if __name__ == '__main__': unittest.main()
