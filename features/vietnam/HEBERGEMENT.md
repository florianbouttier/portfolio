# Hébergement alternatif du carnet

Le déploiement actif est celui du [Mac](MAC.md). Ce dépôt contient aussi le point d’entrée historique `hosted.py` pour un volume persistant. Il n’existe pas de seconde instance de production à maintenir. Ne pas déployer cette alternative pour mettre à jour le site.

Le processus isolé refuse de démarrer sans nom d’hôte ou sans volume monté. Il attend les données locales du voyage sur ce volume. La création d’invitations sur le Mac est réservée au domaine AlphaRank. Un changement d’hébergement nécessiterait de vérifier séparément l’origine HTTPS, la gestion des invitations, les sauvegardes et la continuité des sessions. Ne jamais copier d’accès ou de données de voyage dans l’image du service.

Les tests du carnet utilisent un répertoire temporaire, deux identités synthétiques et un point de montage simulé. Voir le [guide de vérification](README.md).
