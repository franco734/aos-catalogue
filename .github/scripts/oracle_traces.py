"""Instantanés des sources d'une réponse Oracle explicitement validée."""
import hashlib


def empreinte(source):
    champs = ('categorie', 'document', 'section', 'titre', 'texte')
    if any(not isinstance(source.get(cle), str) for cle in champs):
        raise ValueError('Source incomplète')
    return hashlib.sha256('\n'.join(source[cle] for cle in champs).encode('utf-8')).hexdigest()


def creer_trace(corpus, ids):
    if not isinstance(corpus, list) or not ids or len(set(ids)) != len(ids):
        raise ValueError('Sources invalides')
    index = {}
    for source in corpus:
        ident = source.get('id')
        if not isinstance(ident, str) or not ident or ident in index:
            raise ValueError('Identifiant de source invalide ou dupliqué')
        index[ident] = source
    sources = {ident: empreinte(index[ident]) for ident in ids}
    contexte = {ident: empreinte(source) for ident, source in index.items()
                if source.get('categorie') in ('erratum_officiel', 'faq_communautaire')}
    inventaire = '\n'.join(sorted(f'{ident}:{empreinte(source)}' for ident, source in index.items()))
    version = hashlib.sha256(inventaire.encode('utf-8')).hexdigest()
    return {'sources': sources, 'contexteFAQ': contexte, 'version_corpus': version}
