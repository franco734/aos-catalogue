# Publier une réponse Oracle

1. Ouvre l’issue approuvée dans GitHub et relis la question, la réponse et les sources actuelles. Ne publie pas une réponse incertaine.
2. Dans **Actions → Publier les réponses Oracle approuvées → Run workflow**, saisis le numéro de cette issue.
3. Dans **sources**, saisis les identifiants des extraits de `reglesCorpus` que tu as vérifiés, séparés par des virgules. Les propositions créées par l’app indiquent ces identifiants entre crochets dans leurs sources. Les citations doivent être des passages exacts des sources choisies.
4. Pour revalider une réponse existante, recopie dans **remplacer** l’identifiant affiché dans l’app après l’envoi, ou retrouve-le dans `oracleRegles` en recherchant la question. L’ancienne réponse est conservée dans son historique. Laisse ce champ vide pour une nouvelle réponse.
5. Lance le workflow puis vérifie son résultat. Il agit sur `update-aos-novembre-2026` et ferme l’issue seulement après un push réussi. Une réponse trop longue, sans source ou identifiée comme doublon reste ouverte ; corrige-la et relis-la avant de réessayer.

La comparaison des sources et FAQ est prudente : tout changement de FAQ ou d’erratum enregistré dans le corpus demande une revalidation. Une source supprimée archive la réponse. Les changements qui ne figurent pas dans le corpus ne peuvent pas être détectés automatiquement. Les réponses sans trace restent à revalider.

Tests : `python -m unittest -q test_publication_oracle`.
