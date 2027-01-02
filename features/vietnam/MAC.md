# Accès via le Mac

Le service utilisateur io.florianbouttier.vietnam écoute uniquement sur 127.0.0.1:17645 et accepte le Host alpharank.net. Son LaunchAgent démarre à l’ouverture de la session utilisateur et le relance après interruption. Le Mac doit rester éveillé, connecté, avec la session ouverte ; le verrouillage de l’écran convient.

Pour installer ou mettre à jour, exécuter avec le Python du venv Portfolio : `python features/vietnam/mac_service.py install alpharank.net`. Les réinstallations préservent la base et les accès. Les fichiers personnels se trouvent dans ~/Library/Application Support/FlorianHub/Vietnam, dossier privé du compte Mac. Les anciens mots de passe ne sont plus lus.

## Activer un appareil

Depuis le dossier du service avec le Python de Portfolio, `python access.py invite NOM` crée un lien individuel dans le sous-dossier privé `activations/` du Mac. La commande affiche uniquement le chemin du fichier. Garder la même identité lors du remplacement d’un appareil. Transmettre uniquement le fichier de la personne concernée par un canal privé. Ne jamais afficher son contenu dans un terminal partagé ni le déposer dans Git.

Le lien est valable une seule fois pendant 72 heures au maximum. Il faut confirmer sur le téléphone pour l’utiliser. Réémettre un lien pour une identité remplace son invitation précédente et conserve la session existante jusqu’à la nouvelle activation. `python access.py revoke NOM` révoque immédiatement son lien et sa session côté serveur. Un nouveau lien sera nécessaire pour cet appareil. Toutes les sessions prennent fin le 25 janvier 2027 à minuit, heure de Paris.

Le cookie de Voyage est limité à son chemin et ne contient aucune identité. Le serveur ne conserve que des empreintes de liens et de sessions dans `devices.sqlite`. Les fichiers d’invitation restent dans le dossier privé. Ne jamais exporter la base, les invitations ou les fichiers personnels sur GitHub.

## Service

Dans le tunnel Cloudflare qui dessert déjà alpharank.net, ajouter une règle publiée pour ce même hostname et le chemin regex ^/voyage/.*$, en amont de la règle générale. Service HTTP http://127.0.0.1:17645, Host amont alpharank.net. Préserver toutes les règles existantes et le DNS. La route vise uniquement le processus du carnet. Vérifier le certificat public, les réponses anonymes 200 sur le programme et programme.css et 401 sur prive, journal.js, journal.css et retours, le scénario à deux comptes et les réponses du Hub et de son healthcheck avant de partager l’URL. En cas de retour arrière, retirer uniquement cette règle.

L’entrée du Hub peut être activée lors d’un build isolé par PRIVATE_TRAVEL_HOST=alpharank.net. Déployer uniquement après vérification publique de la route et comparaison au build réellement servi.

Arrêt réversible : `launchctl bootout gui/$(id -u)/io.florianbouttier.vietnam`, puis déplacer ~/Library/LaunchAgents/io.florianbouttier.vietnam.plist hors de LaunchAgents pour empêcher le retour à la prochaine connexion. La base reste disponible sur le Mac.

## Mise à jour du programme installé

L’installateur du service Voyage copie les actifs publics déclarés par le serveur, y compris le manifeste, les icônes et le service worker. Comparer les sources à la version déployée avant toute installation. Utiliser uniquement cet installateur pour Voyage, sans relancer le Hub, le tunnel ou une synchronisation de comptes. Contrôler ensuite le domaine en suivant [les tests du carnet](README.md).

Pour un retour arrière, restaurer le contenu public précédent avec une version compatible du service worker. Une simple disparition de `sw.js` ne retire pas les copies déjà installées. En cas de retrait complet, servir d’abord une version qui efface uniquement les caches préfixés `alpharank-voyage-public-` et se désinscrit. Ne pas effacer le stockage du domaine.

Les réservations se trouvent dans `reservations.local.json` et les notes privées dans `notes.local.json` à côté du journal SQLite dans le dossier privé du service, hors du dossier web. Ne jamais les mettre dans Git, le programme, les tests ou le cache. L’installateur ne les remplace pas. Pour une nouvelle confirmation, conserver les autres entrées et les informations plus récentes. Le format est un objet indexé par identifiant de trajet. Chaque entrée respecte le modèle `Booking` de `server.py`. Aucun mot de passe, code personnel, billet ou lien signé dans ce fichier. À chaque affichage authentifié, le serveur relit le fichier. En cas d’absence ou d’erreur, seule la chronologie sans confirmation est disponible.
