#!/usr/bin/env python3
"""publier_oracle.py — Publication des réponses Oracle approuvées
(voir ROADMAP.md du repo aos-explorer, section "Oracle des Règles",
double validation).

Lancé par le workflow GitHub Actions .github/workflows/publier-oracle.yml,
déclenché MANUELLEMENT depuis github.com uniquement (voir l'en-tête du
workflow pour le pourquoi — revue de sécurité du 07/08/2026) :
  1. Récupère les Issues ouvertes étiquetées "approuve-oracle".
  2. Décode le bloc JSON caché dans leur corps (<!-- ORACLE_DATA ... -->),
     créé par l'app (GitHubOracleService.swift, repo aos-explorer).
  3. Ajoute une entrée à oracleRegles dans catalogue.json.
  4. Commit + push catalogue.json.
  5. Ferme les Issues traitées.

Ne touche JAMAIS au reste du catalogue (unités/armes/règles de faction…) —
ça reste produit séparément par ingest.py sur la machine de Benoit,
volontairement laissé manuel (voir la discussion de risque du 01/08/2026 :
ce pipeline-ci ne publie que du contenu déjà validé par un humain avant
son passage ici, jamais de ré-extraction depuis BSData).
"""

import json
import os
import re
import subprocess
import unicodedata
import urllib.request
from oracle_traces import creer_trace

GITHUB_TOKEN = os.environ["GITHUB_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]  # "owner/repo"
API_BASE = f"https://api.github.com/repos/{REPO}"
LABEL_APPROUVE = "approuve-oracle"
FICHIER_CATALOGUE = "catalogue.json"

# ── Garde-fous de publication (revue de sécurité du 07/08/2026) ──────────────
# À savoir : la clé embarquée dans l'app s'authentifie sous l'identité du
# propriétaire du repo. Filtrer les Issues par auteur ne servirait donc à
# RIEN — légitimes et fabriquées portent la même signature. La vraie
# protection est le déclenchement manuel du workflow (voir publier-oracle.yml).
#
# Ces limites ne sont qu'un filet de sécurité complémentaire : elles
# écartent le contenu manifestement aberrant (pavé de texte injecté, liste
# de sources à rallonge) et gardent l'aperçu de relecture lisible.
LIMITES_TAILLE = {
    "question_exemple": 300,
    "reponse": 2000,
    "extrait_regle": 4000,
}
MAX_SOURCES = 10
MAX_MOTS_CLES = 30
MAX_FICHES_PAR_RUN = 10


def requete(url, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {GITHUB_TOKEN}")
    req.add_header("Accept", "application/vnd.github+json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req) as resp:
        contenu = resp.read()
        return json.loads(contenu) if contenu else None


def lister_issues_approuvees():
    numero = os.environ.get("ORACLE_ISSUE", "")
    if not numero.isascii() or not numero.isdigit() or int(numero) < 1:
        raise ValueError("Numéro de réponse approuvée obligatoire")
    issue = requete(f"{API_BASE}/issues/{int(numero)}")
    if (issue.get("state") != "open" or issue.get("pull_request") or
            not any(label.get("name") == LABEL_APPROUVE for label in issue.get("labels", []))):
        raise ValueError("Cette issue n'est pas une réponse ouverte approuvée")
    return [issue]


def fermer_issue(numero):
    requete(f"{API_BASE}/issues/{numero}", method="PATCH", body={"state": "closed"})


def decoder_issue(corps):
    """Extrait le bloc JSON caché dans <!-- ORACLE_DATA … --> (même format
    que GitHubOracleService.swift, côté app)."""
    m = re.search(r"<!-- ORACLE_DATA\s*(.*?)-->", corps, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def refus_eventuel(donnees):
    """Renvoie la raison du refus si la fiche dépasse les garde-fous, sinon
    None. Voir LIMITES_TAILLE pour le rôle exact de ces contrôles."""
    for champ, maximum in LIMITES_TAILLE.items():
        valeur = donnees.get(champ) or ""
        if not isinstance(valeur, str):
            return f"champ '{champ}' n'est pas du texte"
        if len(valeur) > maximum:
            return f"champ '{champ}' trop long ({len(valeur)} > {maximum} caractères)"
        if not valeur.strip():
            return f"champ '{champ}' vide"

    for champ, maximum in (("sources", MAX_SOURCES), ("mots_cles", MAX_MOTS_CLES)):
        valeur = donnees.get(champ) or []
        if not isinstance(valeur, list):
            return f"champ '{champ}' n'est pas une liste"
        if len(valeur) > maximum:
            return f"champ '{champ}' trop fourni ({len(valeur)} > {maximum} entrées)"
        if any(not isinstance(x, str) for x in valeur):
            return f"champ '{champ}' contient autre chose que du texte"
        if champ == "sources" and (not valeur or any(not x.strip() for x in valeur)):
            return "sources absentes ou vides"

    return None


def apercu(numero, donnees):
    """Aperçu lisible dans le journal de l'Action, pour vérifier après coup
    ce qui a été publié sans avoir à rouvrir chaque Issue."""
    reponse = (donnees.get("reponse") or "").replace("\n", " ")
    return (
        f"\n─── Issue #{numero} ───\n"
        f"  Question : {donnees['question_exemple']}\n"
        f"  Réponse  : {reponse[:200]}{'…' if len(reponse) > 200 else ''}\n"
        f"  Sources  : {', '.join(donnees.get('sources') or []) or '(aucune)'}"
    )


def slug(texte):
    normalise = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode("ascii")
    normalise = re.sub(r"[^a-zA-Z0-9]+", "-", normalise).strip("-").lower()
    return normalise[:60] or "question"


def question_normalisee(texte):
    normalise = unicodedata.normalize("NFKD", texte).casefold()
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in normalise if not unicodedata.combining(c))))


def id_unique(base, ids_existants):
    if base not in ids_existants:
        return base
    i = 2
    while f"{base}-{i}" in ids_existants:
        i += 1
    return f"{base}-{i}"


def main():
    issues = lister_issues_approuvees()
    if not issues:
        print("Aucune Issue approuvée à publier.")
        return

    with open(FICHIER_CATALOGUE, encoding="utf-8") as f:
        catalogue = json.load(f)
    catalogue.setdefault("oracleRegles", [])
    ids_existants = {e["id"] for e in catalogue["oracleRegles"]}
    questions_existantes = {question_normalisee(e.get("question_exemple", ""))
                           for e in catalogue["oracleRegles"]}

    numeros_a_fermer = []
    remplacer_id = os.environ.get("ORACLE_REMPLACER", "").strip()
    for issue in issues:
        donnees = decoder_issue(issue.get("body") or "")
        if not donnees or not donnees.get("question_exemple"):
            print(f"Issue #{issue['number']} ignorée (format inattendu, "
                  f"pas créée par l'app).")
            continue

        refus = refus_eventuel(donnees)
        if refus:
            print(f"⚠️  Issue #{issue['number']} REFUSÉE : {refus}. "
                  f"Elle reste ouverte — à examiner à la main.")
            continue

        question = question_normalisee(donnees["question_exemple"])
        demande_remplacement = donnees.get("remplace_id")
        if demande_remplacement and demande_remplacement != remplacer_id:
            print(f"Issue #{issue['number']} ignorée : renseigner l'identifiant de remplacement indiqué dans la proposition.")
            continue
        ancien = next((e for e in catalogue["oracleRegles"] if e.get("id") == remplacer_id), None) if remplacer_id else None
        if remplacer_id and (ancien is None or question_normalisee(ancien.get("question_exemple", "")) != question):
            print(f"Issue #{issue['number']} ignorée : réponse à remplacer absente ou question différente.")
            continue
        if ancien is not None and not isinstance(ancien.get("historique_validations", []), list):
            print(f"Issue #{issue['number']} ignorée : historique invalide, vérification humaine nécessaire.")
            continue
        if ancien is not None and (not isinstance(ancien.get("mots_cles", []), list) or
                                   any(not isinstance(mot, str) for mot in ancien.get("mots_cles", []))):
            print(f"Issue #{issue['number']} ignorée : mots-clés existants invalides.")
            continue
        if question in questions_existantes and ancien is None:
            print(f"Issue #{issue['number']} ignorée : question déjà publiée, vérification humaine nécessaire.")
            continue

        ids_sources = [ident.strip() for ident in os.environ.get("ORACLE_SOURCES", "").split(",") if ident.strip()]
        try:
            trace = creer_trace(catalogue["reglesCorpus"], ids_sources)
        except (KeyError, TypeError, ValueError) as erreur:
            print(f"Issue #{issue['number']} REFUSÉE : sources vérifiées invalides ({erreur}).")
            continue
        index_sources = {source["id"]: source for source in catalogue["reglesCorpus"]}
        passages = [texte.strip() for texte in donnees["extrait_regle"].split("\n\n---\n\n")]
        textes_sources = [index_sources[ident]["texte"] for ident in ids_sources]
        if (any(not passage or not any(passage in texte for texte in textes_sources) for passage in passages)
                or any(not any(passage in texte for passage in passages) for texte in textes_sources)):
            print(f"Issue #{issue['number']} REFUSÉE : citations et sources sélectionnées ne correspondent pas.")
            continue

        if len(numeros_a_fermer) >= MAX_FICHES_PAR_RUN:
            print(f"Limite de {MAX_FICHES_PAR_RUN} fiches par passage atteinte — "
                  f"le reste sera publié au prochain déclenchement.")
            break

        print(apercu(issue["number"], donnees))

        nouvel_id = ancien["id"] if ancien else id_unique(slug(donnees["question_exemple"]), ids_existants)
        ids_existants.add(nouvel_id)
        questions_existantes.add(question)

        mots_cles = list(ancien.get("mots_cles", [])) if ancien else []
        for mot in donnees.get("mots_cles", []):
            if mot not in mots_cles and len(mots_cles) < MAX_MOTS_CLES:
                mots_cles.append(mot)
        fiche = {
            "id": nouvel_id,
            "categorie": ancien.get("categorie", "communaute") if ancien else "communaute",
            "mots_cles": mots_cles,
            "question_exemple": ancien["question_exemple"] if ancien else donnees["question_exemple"],
            "reponse": donnees.get("reponse", ""),
            "extrait_regle": donnees.get("extrait_regle", ""),
            "sources": donnees.get("sources", []),
            "trace_validation": trace,
        }
        if ancien:
            copie = dict(ancien)
            historique = list(copie.pop("historique_validations", []))
            historique.append(copie)
            fiche["historique_validations"] = historique
            catalogue["oracleRegles"][catalogue["oracleRegles"].index(ancien)] = fiche
        else:
            catalogue["oracleRegles"].append(fiche)
        numeros_a_fermer.append(issue["number"])
        print(f"Issue #{issue['number']} → fiche '{nouvel_id}' ajoutée.")

    if not numeros_a_fermer:
        print("Rien à publier (Issues dans un format inattendu, ignorées).")
        return

    with open(FICHIER_CATALOGUE, "w", encoding="utf-8") as f:
        json.dump(catalogue, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")

    subprocess.run(["git", "config", "user.name", "aos-catalogue-bot"], check=True)
    subprocess.run(["git", "config", "user.email", "actions@github.com"], check=True)
    subprocess.run(["git", "add", FICHIER_CATALOGUE], check=True)
    resultat = subprocess.run(
        ["git", "commit", "-m",
         f"Oracle : {len(numeros_a_fermer)} fiche(s) publiée(s) automatiquement"])
    if resultat.returncode == 0:
        subprocess.run(["git", "push", "origin", "HEAD:refs/heads/update-aos-novembre-2026"], check=True)
    else:
        raise RuntimeError("Commit impossible : aucune issue ne sera fermée")

    for numero in numeros_a_fermer:
        fermer_issue(numero)
        print(f"Issue #{numero} fermée.")


if __name__ == "__main__":
    main()
